"""Campaign budget agent: entry point.

B1 baseline (option 2, S04): loads each case's as_of-visible records through
data.py and writes a stub plan that spends nothing. The visible-record counts go
into the rationale so the date filter is exercised on every run.

Usage (from the repo root):
    .venv/bin/python code/main.py                  # all scored cases
    .venv/bin/python code/main.py --cases case_01  # one case (scored or sample)
    .venv/bin/python code/main.py --check          # date-filter checks only
    .venv/bin/python code/main.py --agent --cases case_01,case_03   # runtime model (B7)
    .venv/bin/python code/main.py --agent --workers 8 --run-id full   # all scored, resumable (B8)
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
                          % (agent.code_rationale(plan, request), request["as_of"], summary))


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


RUNS_DIR = os.path.normpath(os.path.join(HERE, "..", ".cache", "runs"))


def _case_line(case_id, t):
    return ("%s: %d call(s), %d+%d tokens (%d cached, %d written), $%.4f, %.0f s, verifier %s%s"
            % (case_id, len(t["calls"]), t["tokens"]["prompt"], t["tokens"]["completion"],
               t["tokens"].get("cached", 0), t["tokens"].get("cache_write", 0),
               t["cost_usd"], t["seconds"],
               "/".join("ok" if not v["errors"] else "%d err" % len(v["errors"])
                        for v in t["verifier"]) or "none",
               ", FALLBACK (%s)" % t["fallback_reason"] if t["fallback"] else ""))


def run_agent(dataset_root, chosen, args):
    """B7 agent loop per case; B8 runs it on a thread pool (--workers) and saves each
    finished case at once to .cache/runs/<run_id>/<case_id>.json. A rerun with the same
    --run-id skips saved cases, so a crashed run resumes. The CSV is written from the
    saved cases in input order. Each case opens and closes its own read-only Dataset in
    its worker thread (sqlite connections cannot cross threads)."""
    import concurrent.futures
    import json
    import time
    run_id = args.run_id or time.strftime("%Y%m%dT%H%M%S")
    purpose = "agent run " + run_id
    run_dir = os.path.join(args.runs_dir, run_id)
    os.makedirs(run_dir, exist_ok=True)
    started = time.time()

    def saved_path(case_id):
        return os.path.join(run_dir, "%s.json" % case_id)

    def one(request):
        ds = Dataset(dataset_root)
        try:
            out = agent.run_case(ds, request, trace_dir=args.traces, purpose=purpose)
        finally:
            ds.close()
        t = out["trace"]
        saved = {"case_id": request["case_id"], "row": out["row"],
                 "summary": {k: t[k] for k in ("calls", "tokens", "cost_usd", "seconds",
                                               "verifier", "fallback", "fallback_reason")}}
        tmp = saved_path(request["case_id"]) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(saved, fh, ensure_ascii=False)
        os.replace(tmp, saved_path(request["case_id"]))
        return request["case_id"], t

    todo = [r for r in chosen if not os.path.isfile(saved_path(r["case_id"]))]
    llm.load_env()
    print("run %s, model %s: %d case(s), %d already saved, %d to run on %d worker(s)"
          % (run_id, os.environ.get("OPENROUTER_MODEL"), len(chosen), len(chosen) - len(todo),
             len(todo), args.workers), flush=True)
    done, failed = 0, []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(one, r): r["case_id"] for r in todo}
        for fut in concurrent.futures.as_completed(futures):
            try:
                case_id, t = fut.result()
            except agent.SecretInTrace:
                raise
            except Exception as exc:  # the case stays unsaved; a rerun retries it
                failed.append(futures[fut])
                print("%s: ERROR %s: %s" % (futures[fut], type(exc).__name__, exc), flush=True)
                continue
            done += 1
            print("[%d/%d] %s" % (done, len(todo), _case_line(case_id, t)), flush=True)
    missing = [r["case_id"] for r in chosen if not os.path.isfile(saved_path(r["case_id"]))]
    if missing:
        print("not written: %d case(s) unsaved (%s); rerun with --run-id %s to resume"
              % (len(missing), ", ".join(missing[:5]), run_id), file=sys.stderr)
        return 1
    rows = []
    for r in chosen:
        with open(saved_path(r["case_id"]), encoding="utf-8") as fh:
            rows.append(json.load(fh)["row"])
    writer.write_rows(args.out, rows)
    s = agent.ledger_summary(llm.DEFAULT_LEDGER, purpose)
    print("wrote %d row(s) to %s in %.0f s" % (len(rows), args.out, time.time() - started))
    print("ledger (%s): %d calls (%d failed), %d input (%d cached, %d written) + %d output "
          "tokens, $%.4f (OpenRouter reports $%.4f)"
          % (purpose, s["calls"], s["failed_calls"], s["prompt_tokens"], s["cached_tokens"],
             s["cache_write_tokens"], s["completion_tokens"], s["cost_usd"],
             s["openrouter_cost_usd"]))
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
                        help="tag for this run's ledger lines and resume folder "
                             "(default: a timestamp)")
    parser.add_argument("--workers", type=int, default=8,
                        help="parallel cases in an agent run (default: %(default)s)")
    parser.add_argument("--runs-dir", default=RUNS_DIR,
                        help="saved cases for resume (default: %(default)s)")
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
        return run_agent(ds.root, chosen, args)
    finally:
        ds.close()


if __name__ == "__main__":
    sys.exit(main())
