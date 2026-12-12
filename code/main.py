"""Campaign budget agent: entry point.

B1 baseline (option 2, S04): loads each case's as_of-visible records through
data.py and writes a stub plan that spends nothing. The visible-record counts go
into the rationale so the date filter is exercised on every run.

Usage (from the repo root):
    .venv/bin/python code/main.py                  # all scored cases
    .venv/bin/python code/main.py --cases case_01  # one case (scored or sample)
    .venv/bin/python code/main.py --check          # date-filter checks only
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from data import Dataset, DatasetNotFound  # noqa: E402
from tools import Tools  # noqa: E402
import writer  # noqa: E402

DEFAULT_DATASET = os.path.normpath(os.path.join(HERE, "..", "dataset"))
DEFAULT_OUT = os.path.normpath(os.path.join(HERE, "..", "output.csv"))


def code_rationale(plan):
    """Code-only rationale from the booking steps (B5). The model writes the
    client-facing one in B7; this stays as the fallback."""
    parts = ["%s in %s $%s (stopped by %s)" % (s["ad_variant_id"], s["scope_id"], s["usd"],
                                                s["stopped_by"])
             for s in plan["booking_steps"] if s["usd"]]
    text = ("Booked " + "; ".join(parts) + "." if parts else "No ad passes, so nothing is booked.")
    if plan["unallocated_budget_usd"]:
        text += " $%s stays unallocated: no other passing ad has room." % plan["unallocated_budget_usd"]
    if plan.get("rationale_sentence"):  # D13: what to test when the question did not ask
        text += " " + plan["rationale_sentence"]
    return text


def stub_row(ds, request):
    """Code-only plan: computed metrics (B4), allocation (B5), comparisons (B6)."""
    counts = ds.visible_counts(request)
    summary = ", ".join("%s %d" % (k.replace("_", " "), v) for k, v in counts.items())
    plan = Tools(ds, request).compute_plan()
    return {
        "case_id": request["case_id"],
        "allocations_json": plan["allocations"],
        "unallocated_budget_usd": plan["unallocated_budget_usd"],
        "decision_metrics_json": plan["decision_metrics"],
        "creative_recommendations_json": [],
        "comparisons_json": plan["comparisons"],
        "evidence_refs_json": [],
        "rationale": "%s Records visible at as_of %s: %s."
                     % (code_rationale(plan), request["as_of"], summary),
    }


def run_checks(ds):
    """B1 date-filter checks. Each names the trap and the record it guards."""
    by_id = {r["case_id"]: r for r in ds.requests()}
    failures = []

    def expect(label, got, want):
        status = "ok  " if got == want else "FAIL"
        print("%s %s: got %r, want %r" % (status, label, got, want))
        if got != want:
            failures.append(label)

    c50 = by_id["case_50"]
    lim50 = ds.ad_limits("case_50", c50["as_of"])
    expect("T2 case_50 visible ad limits (ad-limit_11 reported 2026-01-28 > as_of)",
           len(lim50), 2)
    expect("T2 case_50 visible ad limit IDs",
           sorted(r["limit_id"] for r in lim50), ["ad-limit_09", "ad-limit_10"])
    force50 = ds.limits_in_force("case_50", c50["as_of"])
    expect("T2 case_50 limit in force for ad_01 in scope_287",
           (force50[("scope_287", "ad_01")]["limit_id"],
            force50[("scope_287", "ad_01")]["max_spend_usd"]), ("ad-limit_10", 47.0))

    c62 = by_id["case_62"]
    force62 = ds.limits_in_force("case_62", c62["as_of"])
    expect("N1 case_62 ad-limit_139 (effective 2026-10-11) not in force",
           force62[("scope_674", "ad_135")]["limit_id"], "ad-limit_138")

    c43 = by_id["case_43"]
    ids43 = [r["report_id"] for r in ds.outcome_reports("case_43", c43["as_of"])]
    expect("T3 case_43 outcome-report_1643 dated on as_of is visible",
           "outcome-report_1643" in ids43, True)

    c76 = by_id["case_76"]
    latest76 = ds_latest_outcome(ds, c76, "delivery_850")
    expect("N2 case_76 delivery_850 latest visible count (outcome-report_1713 is after as_of)",
           latest76, 288)

    print("%d check(s) failed" % len(failures) if failures else "all checks passed")
    return 1 if failures else 0


def ds_latest_outcome(ds, request, delivery_id):
    from data import latest_report
    rows = [r for r in ds.outcome_reports(request["case_id"], request["as_of"])
            if r["delivery_id"] == delivery_id and r["event"] == request["success_event"]
            and r["stage"] == "outcome"]
    latest = latest_report(rows, ("delivery_id", "event"))
    return latest[(delivery_id, request["success_event"])]["count"] if latest else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dataset", default=DEFAULT_DATASET,
                        help="kickoff dataset folder (default: %(default)s)")
    parser.add_argument("--out", default=DEFAULT_OUT, help="output CSV (default: %(default)s)")
    parser.add_argument("--cases", default="",
                        help="comma-separated case IDs, scored or sample; default: all scored")
    parser.add_argument("--check", action="store_true", help="run the B1 date-filter checks")
    args = parser.parse_args(argv)

    try:
        ds = Dataset(args.dataset)
    except DatasetNotFound as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    try:
        if args.check:
            return run_checks(ds)
        writer.check_header(ds.root)
        requests = ds.requests()
        if args.cases:
            wanted = [c.strip() for c in args.cases.split(",") if c.strip()]
            known = set(r["case_id"] for r in requests)
            unknown = [c for c in wanted if c not in known]
            if unknown:
                print("error: unknown case ID(s): %s" % ", ".join(unknown), file=sys.stderr)
                return 2
            chosen = [r for r in requests if r["case_id"] in set(wanted)]
        else:
            chosen = [r for r in requests if r["split"] == "scored"]
        rows = [stub_row(ds, r) for r in chosen]
        writer.write_rows(args.out, rows)
        print("wrote %d row(s) to %s" % (len(rows), args.out))
        return 0
    finally:
        ds.close()


if __name__ == "__main__":
    sys.exit(main())
