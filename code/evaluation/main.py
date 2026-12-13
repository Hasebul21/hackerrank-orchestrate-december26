"""B8 evaluator: review every scored case of an output CSV and write the two reports.

Writes, next to this file:
  evaluation.md     one verdict per scored case_id (evaluate.review_case, DECISIONS.md D15),
                    the CSV checks, the hand-traced cases and, when given, the sample scores
  usage_report.md   calls, tokens and cost of one run, from the call ledger

Usage (from the repo root):
    .venv/bin/python code/evaluation/main.py --run-id full-500 \
        [--output output.csv] [--samples scratch/samples37.csv]
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.normpath(os.path.join(HERE, ".."))
ROOT = os.path.normpath(os.path.join(CODE, ".."))
sys.path.insert(0, CODE)

import evaluate  # noqa: E402
import llm  # noqa: E402
import validate  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser(description="Review an output CSV and write the B8 reports.")
    p.add_argument("--output", default=os.path.join(ROOT, "output.csv"))
    p.add_argument("--dataset", default=os.path.join(ROOT, "dataset"))
    p.add_argument("--traces", default=os.path.join(CODE, "traces"))
    p.add_argument("--run-id", required=True, help="the main.py --run-id that wrote the CSV")
    p.add_argument("--ledger", default=llm.DEFAULT_LEDGER)
    p.add_argument("--samples", default=None,
                   help="optional agent output for the 37 sample cases, scored dev and holdout")
    p.add_argument("--out-dir", default=HERE)
    args = p.parse_args(argv)

    csv_result = validate.validate(args.output, os.path.join(args.dataset, "marketing_requests.csv"))
    reviews = evaluate.review_file(args.output, args.dataset, args.traces)
    rows = evaluate.read_csv(args.output)
    hand = [(cid, what) + evaluate.hand_check(rows.get(cid), spec)
            for cid, what, spec in evaluate.HAND_CHECKS]
    sample_text = None
    if args.samples:
        sample_text = evaluate.report(evaluate.score_file(
            args.samples, os.path.join(args.dataset, "sample_output.csv"), ("dev", "holdout")),
            show_fails=True)
    with open(os.path.join(args.out_dir, "evaluation.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(evaluate.evaluation_md(reviews, csv_result, hand, sample_text, args.run_id))
    per_model = evaluate.usage(args.ledger, "agent run " + args.run_id)
    with open(os.path.join(args.out_dir, "usage_report.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(evaluate.usage_report_md(per_model, args.run_id, len(reviews)))

    n_rows, errors = csv_result
    count = {v: sum(1 for r in reviews if r["verdict"] == v) for v in ("PASS", "WARN", "FAIL")}
    print("rows %d; validator %s" % (n_rows, "VALID" if not errors else "INVALID (%d)" % len(errors)))
    print("verdicts: %d PASS, %d WARN, %d FAIL" % (count["PASS"], count["WARN"], count["FAIL"]))
    for r in reviews:
        if r["verdict"] == "FAIL":
            print("  FAIL %s: %s" % (r["case_id"], r["reason"]))
    print("hand-traced: %d/%d as traced" % (sum(1 for h in hand if h[2]), len(hand)))
    for cid, what, ok, detail in hand:
        if not ok:
            print("  DIFFERS %s (%s): %s" % (cid, what, detail))
    t = {k: sum(m[k] for m in per_model.values()) for k in ("calls", "input", "cached", "output", "cost")}
    print("usage (%s): %d calls, %d input (%d cached) + %d output tokens, $%.4f"
          % (args.run_id, t["calls"], t["input"], t["cached"], t["output"], t["cost"]))
    if sample_text:
        print(sample_text)
    return 0 if not errors and not count["FAIL"] else 1


if __name__ == "__main__":
    sys.exit(main())
