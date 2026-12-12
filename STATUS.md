# Status

Updated 2026-12-13, session S07 (b4-metrics). Not committed yet.

## Where we are

B4 (metrics) is done. `code/metrics.py` computes the decision_metrics rows for all three objectives; `compute_plan` and `main.py` now return them. The allocation is still the stub (spends nothing). D4 confirmed and D6 (incentive formula) recorded in your words. Next: B5, allocation (allocate.py).

| Session | Step | State |
|---|---|---|
| S01 | understand the problem | done, committed |
| S02 | explore the data | done, committed |
| S03 | plan v1, decisions D1-D5 | done, committed |
| S04 | B1 skeleton, decision D7 | done, committed (1feb633) |
| S05 | B2 scorer, decision D8 | done, committed (0259e42) |
| S06 | B3 tools, decisions D9, D10 | done, committed (31c0d38) |
| S07 | B4 metrics, D4 confirmed, D6 | done, awaiting review and commit |
| next | B5 allocation | not started |

## What exists in code/

- `main.py`: entry point. `--dataset`, `--out`, `--cases`, `--check`. Rows now carry computed `decision_metrics_json` (from `Tools.compute_plan()`); allocations still `[]`, unallocated = budget.
- `data.py`: unchanged.
- `metrics.py` (new, S07): `decision_rows(perf, request, facts, limits)` → one row per client ad in each eligible scope. `decision_row()` (the function to trace), `pool()` (N8), `primary_metric()`, `secondary_metric()`, `meets_limit()` (exact Fraction compare, operator honored), `tolerance()`, `contribution_from_limit()` (N9 regex on the in-force limit reason).
- `tools.py`: `compute_plan()` returns `decision_metrics` and `metric_basis` (delivery IDs, record refs, formula inputs). `record_question_fact` accepts `secondary_bound` with value `{failures, unresolved, denominator}` (validated); schema allows an object value.
- `tests/`: 79 tests (16 new in `test_metrics.py`).

## Interview trace

`metrics.decision_row()` on case_58 ad_184 scope_241: delivery_698 + delivery_699 pooled (N8); both outcome reports pending (outcome-report_5213, settles 2026-09-01 > deadline 2026-08-31) → primary value null, status pending, qualifying_outcomes null; outcome-report_5214 (17, reported 2026-09-01) is never in the refs. ad_131: $11.20 per outcome, 8.89% ≤ 10, meets_limit true.

## Last verified (S07)

- `.venv/bin/python -m unittest discover -s code/tests -t code`: 79 tests OK (Python 3.9.6). `main.py --check`: all checks passed.
- All 270 sample rows match on primary/secondary value and status, meets_limit, spend_usd and qualifying_outcomes; the row set equals the sample's in all 37 cases.
- Scored traps: case_59 46.65 / 26.00; case_642 ad_191 best 0, worst 2, max_additional_failures 2, meets true (with the bound fact); case_643 1 / 3 / 1, false; case_76 ad_21 83.33% fails, ad_23 88.18% passes, 288 outcomes; case_38 82/1025 meets ≤ 8; case_55 ad_46 0 outcomes → unavailable, value null.
- Mutation checks: strict `<` fails 4 tests; ignoring pending fails 7; `round` instead of `floor` fails case_59.
- Full scored run (`scratch/b4_scored.csv`) and samples (`scratch/b4_samples.csv`) pass validate.py. Scored: 1107 rows; primary 1034 confirmed, 31 pending, 20 projected (incentive), 22 unavailable (10 zero outcomes, 12 net_value rows in 6 cases whose per-unit value is only in the question: needs the model's unit_value fact in B7); secondary 1028 pass, 67 fail, 12 pending.
- Root output.csv not regenerated (runs went to scratch/).

## Dev rows B4 changed (S06 output: `decision_metrics_json` = [] for both)

- case_01 ad_12 scope_29 (Seattle), cost_per_outcome, as_of 2026-06-05. Evidence: delivery_04 $90; outcome-report_08 9 orders (outcome stage, 2026-06-03; outcome-report_07, 28 installs, is funnel); secondary-report_04 pending, denominator 28, settles 2026-06-08; secondary-report_05 (0/28, 2026-06-08) hidden. Ours: spend 90.0, outcomes 9, primary 10.0 confirmed, secondary null pending, meets_limit null. Sample: primary 10.0 confirmed, secondary null pending, meets_limit null. Match (D4). Hand-checked by the agent with `sqlite3 -readonly` in S07.
- case_03 ad_06 scope_76, max_confirmed_outcomes (the only sample of this objective), as_of 2026-12-11. Evidence: delivery_36 $64; outcome-report_72 15 net fulfilled units; secondary-report_40 1/24 = 4.17% ≤ 6. Ours: spend 64.0, outcomes 15, primary 15 count confirmed, secondary 4.17 confirmed, meets_limit true. Sample: same values. Match (N10). It is the scope's only passing ad (ad_08 19 fails at 17.39%, ad_11 pending), which B5 must book.

## Scores

Dev: decision exact 2/28 (unchanged, allocation is B5). Metric fields 212/212 (100%) on primary status, primary value, secondary status, secondary value, meets_limit (S06: 0%). Holdout not looked at.

## Open items

- Decided in S07: incentive net_value status `projected` (in D6); D6 written in your words; secondary `numerator`/`denominator` only when the question asks for counts, through a `report_counts` question fact (D11; the counts stay in `metric_basis` either way).
- Neither case_636 nor case_637 asks for counts in plain words ("how much room remains above the experiment's minimum", "calculate the shortfall"), yet their samples show counts. Our rows for them have no counts unless the model records report_counts. No score effect (the evaluator ignores these keys). B7 prompt item.
- Net value per-unit order: request `outcome_value_usd` first, then a unit_value fact for the ad, then a general one. Incentive contribution: in-force limit reason first (regex works for all 10), then a fact.
- Carried from S06: get_performance size is a B7 cost item; README placeholders until B8; evaluation/ placeholders until B8.
- OpenRouter spend so far: $0.000076 (1 call). S07 made no model calls.
