# Status

Updated 2026-12-13, session S08 (b5-allocation). Not committed yet.

## Where we are

B5 (allocation) is done. `code/allocate.py` ranks every passing (ad, scope) pair and fills caps in order (D12, my decision this session); `compute_plan` and `main.py` now return real allocations. Dev decision exact 28/28 (S07: 2/28). Next: B6, comparisons (comparisons.py).

| Session | Step | State |
|---|---|---|
| S01 | understand the problem | done, committed |
| S02 | explore the data | done, committed |
| S03 | plan v1, decisions D1-D5 | done, committed |
| S04 | B1 skeleton, decision D7 | done, committed (1feb633) |
| S05 | B2 scorer, decision D8 | done, committed (0259e42) |
| S06 | B3 tools, decisions D9, D10 | done, committed (31c0d38) |
| S07 | B4 metrics, D4 confirmed, D6 | done, committed (69b0e30) |
| S08 | B5 allocation, decision D12 | done, awaiting review and commit |
| next | B6 comparisons | not started |

## What exists in code/

- `allocate.py` (new, S08): `candidates()` (who passes and why the others are dropped), `question_filter()` (min_outcomes, required_wording), `efficiency()`, `rank_key()` (D12 then D3), `book()` (the function to trace), `allocate()` (one case, asserts the sum rule). Money in integer cents.
- `tools.py`: `compute_plan()` now returns `allocations`, `unallocated_budget_usd`, `booking_steps` (each with `stopped_by`: budget, scope cap or ad limit ID), `ranking` and `not_funded` (with reasons), plus the B4 fields.
- `main.py`: rows carry the computed allocation; rationale is a code-written line from the booking steps (fallback; the model writes the real one in B7).
- `tests/`: 100 tests (21 new in `test_allocate.py`; `test_output.py` case_01 now expects 110/55/15).

## Interview trace

`allocate.book()` on case_26 (budget $162): ad_120 Florida ($4.50) → $25, stopped by ad-limit_06; ad_120 California ($4.82) → $87, stopped by the scope_113 cap; ad_117 Florida ($7.11) → $50, stopped by the budget (Florida cap $105 has $80 left). Unallocated 0.

## Last verified (S08)

- `.venv/bin/python -m unittest discover -s code/tests -t code`: 100 tests OK (Python 3.9.6). `main.py --check`: all checks passed. py_compile OK; no `match` or `| None` in allocate.py.
- Dev (`scratch/b5_dev.csv`): decision_exact 28/28, alloc pairs 45/45, metric fields 212/212. Holdout not scored.
- Scored traps without facts: case_50 47/68/51, case_88 81/68/17, case_43 ad_41 160, case_62 ad_136 62 + 63 left, case_58 ad_131 120, case_38 nothing in scope_330, case_76 ad_23 135, case_46 ad_58 scope_1082 135, case_326 ad_61 (D3 tie), case_37 ad_98 Colorado + Texas $35, case_526 ad_97 Colorado, case_59 ad_101 135.
- With hand-written facts: case_642 → ad_191 $140; case_643 → ad_191 nothing (ad_107 funded); case_599 → ad_58 $135; case_36 → ad_09 $125; case_43 "at least 9" changes nothing.
- Incentive cases (D6): 9 of 10 book one ad at the full budget; case_470 books nothing (both nets negative: −35.25, −44.00).
- Mutation checks: one winner per scope fails 3 tests; ignoring ad limits fails 6; net value ranked by amount instead of per dollar fails 2; funding pending rows fails 5.
- Full scored run (`scratch/b5_scored.csv`, 2 s): validate.py VALID, 500 rows. 392 cases fund 1 pair, 100 fund 2, 8 fund none; 372 spend the whole budget; 12 put two ads in one scope.
- The 8 unfunded: 6 net_value cases with no per-unit value (case_36, 44, 158, 296, 532, 569: need the B7 unit_value fact), case_429 (both ads fail ≥ 94), case_470 (negative incentive nets).
- Root output.csv not regenerated (runs went to scratch/).

## Dev rows B5 changed (S07 output: `allocations_json` = [], unallocated = budget, for both)

- case_01, cost_per_outcome, budget $180, as_of 2026-06-05, uninstall rate ≤ 10. Evidence: Seattle ad_13 delivery_03 $90 / 15 orders (outcome-report_06) = $6.00, secondary-report_03 1/30 = 3.33% passes; Boston ad_12 delivery_02 $72 / 8 (outcome-report_04) = $9.00, secondary-report_02 1/25 = 4% passes, ad-limit_01 $55; Boston ad_13 3/25 = 12% fails (secondary-report_01); Seattle ad_12 pending (secondary-report_04, settles 06-08). Scope caps: Seattle scope_29 $110, Boston scope_110 $70. Ours: ad_13 Seattle $110 (scope cap), ad_12 Boston $55 (ad-limit_01), $15 unallocated. Sample: same. Match.
- case_26, cost_per_outcome, budget $162, as_of 2026-07-23, return rate ≤ 12. Evidence: passing ranked by cost: ad_120 Florida delivery_430 $72 / 16 = $4.50 (secondary-report_480 5.88%), ad_120 California delivery_422 $82 / 17 = $4.82 (secondary-report_471 5.56%), ad_118 California delivery_424 $56 / 11 = $5.09 (secondary-report_474 8.33%), ad_117 Florida delivery_432 $64 / 9 = $7.11 (secondary-report_483 10.0%). ad_121 is cheapest in both states but fails (18.18%, 17.39%); ad_117 California and ad_118 Florida are pending (secondary-report_472, _481 settle 07-24; _473 and _482, 0/15, reported 07-24, are hidden). ad-limit_06 caps ad_120 Florida at $25. Caps: Florida scope_70 $105, California scope_113 $87; Osaka and Cape Town ineligible. Ours: ad_120 Florida $25 (ad limit), ad_120 California $87 (scope cap), ad_118 California $0 (cap used), ad_117 Florida $50 (budget), $0 unallocated. Sample: same three bookings, 0 unallocated. Match. Hand check: read-only sqlite3 commands in DECISIONS.md D12.

## Scores

Dev: decision exact 28/28. Metric fields 212/212. Comparisons 0/6 and evidence recall 0% (B6, B7).

Holdout, scored in S08 at your request (`scratch/b5_samples.csv`, all 37 samples, after the code was final; no code changed after seeing it): decision exact 9/9, alloc pairs 14/14, metric fields 58/58, comparisons 0/3. This is the first holdout score; plan.md B8 planned one score after dev freeze, so B8's holdout score is now a second look. case_16's sample allocation was also seen earlier in S08 (D12 note).

## Open items

- Decided in S08: D12 rank and fill; plan.md B5 updated; holdout rule recorded (no holdout case opened again before B8).
- required_wording fact shape (my choice in code, not yet a decision): one fact per ad the model checked, value true or false; when any ad is true, only true ads may be funded. B7 prompt item.
- Value guards (code, plan.md §0 line 10): net_value must be > 0; max_confirmed_outcomes needs at least 1 outcome. No dev case changes.
- Carried: 6 net_value cases need the unit_value fact (B7); case_636/637 counts (B7 prompt); get_performance size (B7 cost); README and evaluation/ placeholders (B8).
- OpenRouter spend so far: $0.000076 (1 call). S08 made no model calls.
