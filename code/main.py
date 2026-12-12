"""Campaign budget agent: entry point.

B1 baseline (option 2, S04): loads each case's as_of-visible records through
data.py and writes a stub plan that spends nothing. The visible-record counts go
into the rationale so the date filter is exercised on every run.

Usage (from the repo root):
    .venv/bin/python code/main.py                  # all scored cases
    .venv/bin/python code/main.py --cases case_01  # one case (scored or sample)
    .venv/bin/python code/main.py --check          # date-filter checks only
    .venv/bin/python code/main.py --agent --cases case_01,case_03   # runtime model (B7)
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import agent  # noqa: E402
import llm  # noqa: E402
from data import Dataset, DatasetNotFound  # noqa: E402
from tools import Tools  # noqa: E402
import writer  # noqa: E402

DEFAULT_DATASET = os.path.normpath(os.path.join(HERE, "..", "dataset"))
DEFAULT_OUT = os.path.normpath(os.path.join(HERE, "..", "output.csv"))


def stub_row(ds, request):
    """Code-only plan: computed metrics (B4), allocation (B5), comparisons (B6)."""
    counts = ds.visible_counts(request)
    summary = ", ".join("%s %d" % (k.replace("_", " "), v) for k, v in counts.items())
    plan = Tools(ds, request).compute_plan()
    return agent.code_row(request, plan, "%s Records visible at as_of %s: %s."
                          % (agent.code_rationale(plan), request["as_of"], summary))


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


def run_agent(ds, chosen, args):
    """B7: one agent loop per case, in input order. Prints one line per case and
    the run's ledger totals."""
    import time
    run_id = args.run_id or time.strftime("%Y%m%dT%H%M%S")
    purpose = "agent run " + run_id
    rows, started = [], time.time()
    for r in chosen:
        out = agent.run_case(ds, r, trace_dir=args.traces, purpose=purpose)
        t = out["trace"]
        rows.append(out["row"])
        print("%s: %d call(s), %d+%d tokens, $%.4f, %.0f s, verifier %s%s"
              % (r["case_id"], len(t["calls"]), t["tokens"]["prompt"], t["tokens"]["completion"],
                 t["cost_usd"], t["seconds"],
                 "/".join("ok" if not v["errors"] else "%d err" % len(v["errors"])
                          for v in t["verifier"]) or "none",
                 ", FALLBACK (%s)" % t["fallback_reason"] if t["fallback"] else ""))
    writer.write_rows(args.out, rows)
    s = agent.ledger_summary(llm.DEFAULT_LEDGER, purpose)
    print("wrote %d row(s) to %s in %.0f s" % (len(rows), args.out, time.time() - started))
    print("ledger (%s): %d calls (%d failed), %d input + %d output tokens, $%.4f (OpenRouter "
          "reports $%.4f)" % (purpose, s["calls"], s["failed_calls"], s["prompt_tokens"],
                              s["completion_tokens"], s["cost_usd"], s["openrouter_cost_usd"]))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dataset", default=DEFAULT_DATASET,
                        help="kickoff dataset folder (default: %(default)s)")
    parser.add_argument("--out", default=DEFAULT_OUT, help="output CSV (default: %(default)s)")
    parser.add_argument("--cases", default="",
                        help="comma-separated case IDs, scored or sample; default: all scored")
    parser.add_argument("--check", action="store_true", help="run the B1 date-filter checks")
    parser.add_argument("--agent", action="store_true",
                        help="run the runtime model agent (B7); default is the code-only plan")
    parser.add_argument("--traces", default=agent.DEFAULT_TRACE_DIR,
                        help="agent trace folder (default: %(default)s)")
    parser.add_argument("--run-id", default=None,
                        help="tag for this run's ledger lines (default: a timestamp)")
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
        if not args.agent:
            rows = [stub_row(ds, r) for r in chosen]
            writer.write_rows(args.out, rows)
            print("wrote %d row(s) to %s" % (len(rows), args.out))
            return 0
        return run_agent(ds, chosen, args)
    finally:
        ds.close()


if __name__ == "__main__":
    sys.exit(main())
