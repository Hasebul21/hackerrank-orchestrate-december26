# Status

Updated 2026-12-13, session S10 (b7-agent). Not committed yet.

## Where we are

B7 (model agent) is built and run on 5 dev cases. The model records question facts and writes text; code writes every number (D14, option A). `verify.verify_draft()` gates each draft (rule IDs S1, R1-R2, C1-C4, K1-K3, T1-T3); one retry, then the code-only row. Tests 142 OK. 5 dev cases: decision exact 5/5, evidence recall 58% (was 0%), $0.123 per case. Next: B8 (workers, evaluation.md, usage_report.md, full run), after the open B7 items below.

| Session | Step | State |
|---|---|---|
| S01 | understand the problem | done, committed |
| S02 | explore the data | done, committed |
| S03 | plan v1, decisions D1-D5 | done, committed |
| S04 | B1 skeleton, decision D7 | done, committed (1feb633) |
| S05 | B2 scorer, decision D8 | done, committed (0259e42) |
| S06 | B3 tools, decisions D9, D10 | done, committed (31c0d38) |
| S07 | B4 metrics, D4 confirmed, D6 | done, committed (69b0e30) |
| S08 | B5 allocation, decision D12 | done, committed (ba3568e) |
| S09 | B6 comparisons, decision D13 | done, committed (9390729) |
| S10 | B7 model agent, decision D14 | built, 5 dev cases run; awaiting review and commit |
| next | B8 evaluator and full run | not started |

## What exists in code/

- New in S10: `agent.py` (`run_case()` tool loop on OpenRouter with `submit_draft`; `build_row()` and `merge_comparisons()` put the model's text into the code's plan; `code_row()` and `code_rationale()` moved here from main.py; traces to `code/traces/<case_id>.json` with images as file paths and a key scan before saving; `ledger_summary()`). `verify.py` (`verify_draft()`, the function to trace; `known_ids()`, `allowed_numbers()`, `ungrounded()`). `prompts/agent_system.md`. `main.py --agent [--run-id X] [--traces DIR]`; without `--agent` the output is byte for byte the S09 one (checked on all 500). `evaluate.py --cases` scores a subset of a split. Tests: `test_verify.py` (14), `test_agent.py` (7, fake model).

- `comparisons.py` (new, S09): `analyze()` and `pool_arm()` (analyzed rows; N8 pooling; out-of-cohort delivery left out), `change_elements()` (T14), `asks_for_test()` (D13 keyword fallback), `check_test_fact()` (numbers must be in the quote), `test_feasibility()` (the function to trace: cost, available, delivery and review days, fits fields), `propose()`, `decision_rule()`, `evidence_gap()` (D13 rationale sentence). `tools.py`: fact kinds `test_requested`, `test_deadline`; `test_price` and `test_date` now take dicts; `compute_plan()` returns `comparisons`, `comparison_basis`, `rationale_sentence`. `main.py` writes `comparisons_json` and appends the sentence.
- `tests/test_comparisons.py` (19 new). `test_tools.py`: the B3 quote test now uses the dict shape of `test_price`.
- `allocate.py` (new, S08): `candidates()` (who passes and why the others are dropped), `question_filter()` (min_outcomes, required_wording), `efficiency()`, `rank_key()` (D12 then D3), `book()` (the function to trace), `allocate()` (one case, asserts the sum rule). Money in integer cents.
- `tools.py`: `compute_plan()` now returns `allocations`, `unallocated_budget_usd`, `booking_steps` (each with `stopped_by`: budget, scope cap or ad limit ID), `ranking` and `not_funded` (with reasons), plus the B4 fields.
- `main.py`: rows carry the computed allocation; rationale is a code-written line from the booking steps (fallback; the model writes the real one in B7).
- `tests/`: 100 tests (21 new in `test_allocate.py`; `test_output.py` case_01 now expects 110/55/15).

## Last verified (S10)

- `.venv/bin/python -m unittest discover -s code/tests -t code`: 142 tests OK (Python 3.9.6), after the unit_value and min_outcomes fixes below. py_compile OK; no `match`, `| None` or `:=` in agent.py, verify.py. `main.py --check` passes.
- Mutation checks, each fails 2 tests: R2 switched off, T2 switched off, merge copying every model key.
- Verifier calibration on the 28 dev sample texts (`scratch/b7_calibrate.py`): only T2 fires (25), as planned; no false R1, R2, C or K rejection. 0.8 s for 28.
- Agent run `s10-b7-dev5` (`scratch/b7_dev5.csv`, case_01, case_03, case_12, case_13, case_34): VALID; verifier ok on the first try in all 5, no fallback. Decision exact 5/5, metric fields 31/31 each, comparisons 3/3 (same as code-only `scratch/b7_code5.csv`); evidence recall 51/88 (code-only 0/88). Frames sent as image input in case_34 and case_01 (4 each). Key scan of traces, ledger and output: no hit.
- Ledger: 21 calls (0 failed), 250,827 input + 11,164 output tokens, $0.6133 (OpenRouter reports the same). Per case 4.2 calls, ~50k in, ~2.2k out, $0.123, 17 s sequential. Estimate for 500: about $61 ($55-75), ~2,100 calls; 2.4 h sequential or ~20-25 min on 8 workers (B8).
- Holdout not opened or scored. Root output.csv not regenerated.

## Dev rows B7 changed (code-only S09 text vs agent)

Numbers unchanged in both; only text columns changed.

- case_34, cost_per_outcome, budget $0, as_of 2026-06-15, uninstall ≤ 10. Evidence: scope_125 Seattle eligible, cap $0; delivery_520 ad_13 $54, outcome-report_1040 9 orders = $6.00; secondary-report_581 3/42 = 7.14%; segments video-segment_443 (0-3 s, 7 / 980 = 0.71 per 100), _444 (3-4 s, 11 / 598 = 1.84), _473 (4-7.8 s, 29 / 549 = 5.28), _474 (7.8-10.005 s, 6 / 301 = 1.99). Ours: creative ad_13 "video opening", reference 00:00–00:03 and 00:04–00:07.8, reason 0.71 vs 5.28 per 100; proposed arms "current opening" / "order-ahead phone scene moved to the opening", decision_rule with "at or below 10%"; 9 evidence refs (8/8 sample IDs). Sample: "Open on the pickup-time selector", reference 00:04–00:07.8, source video-segment_473. **Model misread:** it calls the 4-7.8 s scene the "Order ahead in the app" phone shot. The frame at 4.0 s still shows that shot; a frame at 6.0 s shows the pickup-time selector ("Pick the time that works for you"). Cause: D2 cuts frames only at segment starts. Timestamps and numbers are right; the scene label is wrong.
- case_13, cost_per_outcome, budget $200, as_of 2026-01-19, deadline 2026-01-22, no-show ≤ 15. Ours: [] and $200 (unchanged); rationale names the 3 failing Northeast ads (25.0%, 28.57%, 25.0%), the West Coast reports settling Jan 23 after the deadline, carries the D13 sentence word for word, and adds that ad_56 would need at most 1 no-show of 9 (1/9 = 11.1%). 13 evidence refs; recall 11/21: it cites outcome-report_402 etc. inside the secondary refs' detail instead of as their own source_id, and leaves out delivery_203, delivery_209. Sample: "Hold the spend ... Revisit ad_56 once its Jan 20 report lands if it meets the 15% cap. The West Coast report arrives Jan 23, a day after the booking deadline." Agree.

## Interview trace

B7: `verify.verify_draft()` on case_01. The worked sample text plus "... would change the plan." passes. Add evidence `secondary-report_05` → `R1 ... not a record this case can see at as_of 2026-06-05` (it is reported 2026-06-08). Add "$7.25 per order" → `R2 ... number(s) 7.25 match no computed or record value`. Drop the change sentence → `T2 ... ($15 unallocated)`.

Earlier (B5): `allocate.book()` on case_26 (budget $162): ad_120 Florida ($4.50) → $25, stopped by ad-limit_06; ad_120 California ($4.82) → $87, stopped by the scope_113 cap; ad_117 Florida ($7.11) → $50, stopped by the budget (Florida cap $105 has $80 left). Unallocated 0.

## Last verified (S09)

- `.venv/bin/python -m unittest discover -s code/tests -t code`: 119 tests OK (Python 3.9.6), after the case_13 wording fix. py_compile OK; no 3.10+ syntax. `main.py --check` passes.
- Mutation checks, each fails at least one test: round for ceil, strict `<` deadline, fee left out, pooling the out-of-cohort delivery, always propose, crediting a multi-element test.
- Dev (`scratch/b6_dev.csv`): decision exact 28/28, metric fields 212/212, comparisons 5/6. The miss is case_636: the code-only run has no `test_price` fact (B7 model item); with the hand fact it matches the sample ($50, $60, fits true).
- Scored run (`scratch/b6_scored.csv`, 2.5 s): VALID, 500 rows; allocations, unallocated and metrics identical to B5 in all 500. 96 analyzed rows, 172 proposed, 39 rationales with the D13 sentence. Holdout not scored.
- Hand facts: case_88 → $50 / $17 / fits_budget false / result 2026-01-31 / fits_deadline true; case_50 → $50 / $51 / true / true.

## Earlier verification (S08)

- `.venv/bin/python -m unittest discover -s code/tests -t code`: 100 tests OK (Python 3.9.6). `main.py --check`: all checks passed. py_compile OK; no `match` or `| None` in allocate.py.
- Dev (`scratch/b5_dev.csv`): decision_exact 28/28, alloc pairs 45/45, metric fields 212/212. Holdout not scored.
- Scored traps without facts: case_50 47/68/51, case_88 81/68/17, case_43 ad_41 160, case_62 ad_136 62 + 63 left, case_58 ad_131 120, case_38 nothing in scope_330, case_76 ad_23 135, case_46 ad_58 scope_1082 135, case_326 ad_61 (D3 tie), case_37 ad_98 Colorado + Texas $35, case_526 ad_97 Colorado, case_59 ad_101 135.
- With hand-written facts: case_642 → ad_191 $140; case_643 → ad_191 nothing (ad_107 funded); case_599 → ad_58 $135; case_36 → ad_09 $125; case_43 "at least 9" changes nothing.
- Incentive cases (D6): 9 of 10 book one ad at the full budget; case_470 books nothing (both nets negative: −35.25, −44.00).
- Mutation checks: one winner per scope fails 3 tests; ignoring ad limits fails 6; net value ranked by amount instead of per dollar fails 2; funding pending rows fails 5.
- Full scored run (`scratch/b5_scored.csv`, 2 s): validate.py VALID, 500 rows. 392 cases fund 1 pair, 100 fund 2, 8 fund none; 372 spend the whole budget; 12 put two ads in one scope.
- The 8 unfunded: 6 net_value cases with no per-unit value (case_36, 44, 158, 296, 532, 569: need the B7 unit_value fact), case_429 (both ads fail ≥ 94), case_470 (negative incentive nets).
- Root output.csv not regenerated (runs went to scratch/).

## Dev rows B6 changed (S08 output: `comparisons_json` = [], no test sentence)

10 dev rows changed: comparisons in case_01, case_30, case_33, case_34, case_636; the D13 sentence in case_09, case_11, case_13, case_19, case_26. Allocations, unallocated and metrics unchanged in all 28.

- case_19, cost_per_outcome, budget $182, as_of 2026-07-07, substitution rate ≤ 7. The question does not ask for a test. Evidence: Chicago scope_28 cap $0; Atlanta scope_74 cap $81. ad_82 delivery_302 $69 / 20 (outcome-report_604) = $3.45, secondary-report_337 1/21 = 4.76% passes; ad_84 delivery_303 $54 / 17 (outcome-report_606) = $3.18, secondary-report_338 pending until 07-08 (secondary-report_339, 0/18, reported 07-08, hidden); ad_81 $3.64 fails at 18.52%; ad_83 $4.87 passes but the cap is used. Ours: ad_82 Atlanta $81, $101 unallocated, comparisons [], rationale adds "More evidence could change this plan: ad_84 in scope_74 has its substitution rate pending until 2026-07-08, so test it against the funded ad once it settles and switch only if it meets the <= 7% limit." Sample: same allocation, comparisons [], rationale "Ad_84 would be cheaper at $3.18 versus $3.45 per fulfilled order, but its substitution report is due Jul 8." Agree. Hand check: DECISIONS.md D13.
- case_34, cost_per_outcome, budget $0, as_of 2026-06-15, uninstall rate ≤ 10. The question asks for "a single opening edit for a future test". Evidence: ad_13 Seattle scope_125 delivery_520 $54 / 9 (outcome-report_1040) = $6.00, secondary-report_581 3/42 = 7.14% passes; segments video-segment_443 (0–3 s, 7 CTA clicks / 980 starts), _444 (3–4 s, 11 / 598), _473 (4–7.8 s, 29 / 549), _474 (7.8–10 s, 6 / 301). Ours: [] and 0; one proposed row, arms "current ad_13" / "ad_13 with the tested change", varied "the creative element the question asks to test", held_fixed Seattle audience, placement, offer, dates, spend per arm; decision_rule names cost per first fulfilled attributed app order and uninstalls at or below 10%. No cost fields (the question prices nothing). Sample: proposed, arms "Current pickup video opening" / "Pickup-time selector first", varied "opening shot", held_fixed copy, store audience, offer, same rule. Status and IDs agree (scored match); the arm and varied words are the code fallback, and the model writes them from the segments in B7.

## Dev rows B5 changed (S08; S07 output: `allocations_json` = [], unallocated = budget, for both)

- case_01, cost_per_outcome, budget $180, as_of 2026-06-05, uninstall rate ≤ 10. Evidence: Seattle ad_13 delivery_03 $90 / 15 orders (outcome-report_06) = $6.00, secondary-report_03 1/30 = 3.33% passes; Boston ad_12 delivery_02 $72 / 8 (outcome-report_04) = $9.00, secondary-report_02 1/25 = 4% passes, ad-limit_01 $55; Boston ad_13 3/25 = 12% fails (secondary-report_01); Seattle ad_12 pending (secondary-report_04, settles 06-08). Scope caps: Seattle scope_29 $110, Boston scope_110 $70. Ours: ad_13 Seattle $110 (scope cap), ad_12 Boston $55 (ad-limit_01), $15 unallocated. Sample: same. Match.
- case_26, cost_per_outcome, budget $162, as_of 2026-07-23, return rate ≤ 12. Evidence: passing ranked by cost: ad_120 Florida delivery_430 $72 / 16 = $4.50 (secondary-report_480 5.88%), ad_120 California delivery_422 $82 / 17 = $4.82 (secondary-report_471 5.56%), ad_118 California delivery_424 $56 / 11 = $5.09 (secondary-report_474 8.33%), ad_117 Florida delivery_432 $64 / 9 = $7.11 (secondary-report_483 10.0%). ad_121 is cheapest in both states but fails (18.18%, 17.39%); ad_117 California and ad_118 Florida are pending (secondary-report_472, _481 settle 07-24; _473 and _482, 0/15, reported 07-24, are hidden). ad-limit_06 caps ad_120 Florida at $25. Caps: Florida scope_70 $105, California scope_113 $87; Osaka and Cape Town ineligible. Ours: ad_120 Florida $25 (ad limit), ad_120 California $87 (scope cap), ad_118 California $0 (cap used), ad_117 Florida $50 (budget), $0 unallocated. Sample: same three bookings, 0 unallocated. Match. Hand check: read-only sqlite3 commands in DECISIONS.md D12.

## Scores

Dev: decision exact 28/28. Metric fields 212/212 (code-only, S09). B7 agent on 5 dev cases (S10): decision exact 5/5, metric fields 31/31, comparisons 3/3, evidence recall 51/88 (58%; code-only 0%). The other 23 dev cases have not been run through the agent.

Holdout, scored in S08 at your request (`scratch/b5_samples.csv`, all 37 samples, after the code was final; no code changed after seeing it): decision exact 9/9, alloc pairs 14/14, metric fields 58/58, comparisons 0/3. This is the first holdout score; plan.md B8 planned one score after dev freeze, so B8's holdout score is now a second look. case_16's sample allocation was also seen earlier in S08 (D12 note).

## Open items

- Added in S10 (B7), for you to decide before B8:
  - **Evidence recall 58%.** The model names outcome reports inside a secondary ref's detail instead of as their own source_id (case_13 11/21, case_03 5/25). Option: one prompt line ("give each report its own source_id: the outcome and the secondary report of every decision row") or code-added refs from `metric_basis`.
  - **Rationale length.** case_01 and case_13 write 5-6 sentences; samples use 2-4. T3 allows 6 sentences / 900 characters. Option: tighten to 4.
  - **Cost.** Input is ~80% of the cost ($0.50 of $0.61). Prompt caching is not built.
  - B7 plan items not yet checked on a real run: case_275 (new still, null ad_variant_id) and case_68 (peer idea citing delivery_1977 / ad_95). Both are scored cases; the verifier rules they need (C1, R1) are tested.
- Fixed in S10: **video frames at segment midpoints (D2 changed at my request).** case_34's first run labelled video-segment_473 (4–7.8 s) the "Order ahead in the app" shot because the 4.0 s frame still showed it. `tools._images()` now cuts one frame at each segment's midpoint (ad_13: 1.5, 3.5, 5.9, 8.902 s), labelled with segment ID and bounds (`agent._image_label()`); prompt line updated. Test `test_ad_13_frames_at_segment_midpoints`. 142 tests OK. case_34 rerun (`scratch/b7_case34_mid.csv`, run `s10-b7-case34-mid`, 4 calls, 35,363 + 1,974 tokens, $0.0905, 17 s): creative now "replace the 'Coffee break? We've got you.' opening with the pickup-time selector scene ('Pick the time that works for you')", reference 00:00–00:03 and 00:04–00:07.8, both scenes checked against the frames; proposed arms "current opening" / "pickup-time selector as the opening"; verifier ok first try; decision exact 1/1, comparisons 1/1, evidence recall 7/8 (was 8/8: it left out video-segment_444, the 3–4 s segment, and added delivery_520). case_01 also sends ad_13 frames and was not rerun. `code/traces/case_34.json` is the new run; the first run's trace was overwritten.
- Fixed in S10: **unit_value quote check (T1).** Before, a `unit_value` fact was accepted when its quote was in the question, even if the number was not in the quote: value 30 with the true quote "$22 per qualifying unit for ad_09" (case_36) was accepted. Now `tools.check_unit_value()` (called from `record_question_fact`) refuses a value that is not a number, a number not written in the quote ("unit_value 30 is not written in the quote"), a negative value without a minus sign in the quote, and a quote that names another ad ("$25 for ad_11" for ad_09: "the quote names ad_11, not ad_09"). Test `test_unit_value_must_be_written_in_its_quote` (test_tools.py): it failed before the fix; switching off the ad-name rule makes it fail again. Checks: 141 tests OK; code-only scored run byte for byte the same in all 500 rows (`scratch/b7_code_scored_fix.csv`); the true quotes of all 6 unit_value cases are still accepted and fund the same (case_36 ad_09 $125, case_44 ad_50 $125, case_158 ad_123 $155, case_296 ad_124 $155, case_532 ad_11 $125, case_569 ad_51 $125). Not rerun through the model.
- Fixed in S10: **min_outcomes quote check.** Before, value 500 with the true case_43 quote "Require at least 9 confirmed outcomes" was accepted. Now `tools.check_min_outcomes()` (called from `record_question_fact`) needs a whole number of at least 1, written in the quote as a count: digits not after "$" and not before "%", or a number word ("two"). So "at least $40 of media per arm" and "at least 90%" cannot become a minimum count. Test `test_min_outcomes_must_be_written_in_its_quote` (test_tools.py) failed before the fix; with the check switched off, it fails again. `test_min_outcomes_removes_small_ads` (test_allocate.py) recorded 1000 with the quote that says 9, which is now refused; it tests the B5 filter, so it now puts the fact straight into the accepted facts. Checks: 142 tests OK; code-only scored run byte for byte the same in all 500 rows (`scratch/b7_code_scored_fix2.csv`); all 40 scored cases with "Require at least N confirmed outcomes before funding an unproven option" accept their true quote, and the fact changes no allocation in any of them (as in S03). Not rerun through the model.
- Known verifier limit (S10, not fixed): R2 checks that a number can be made from the data, not that the sentence uses it for the right ad. case_01 "Seattle video costs $9.00 per order" passes, though $9.00 is the Boston text ad's cost.
- Done in S10: the S09 B7 items (test_* facts in the prompt; the model rewrites arms, varied, held_fixed, finding; T1 requires the D13 sentence).

- Added in S09: D13. Agent's choice, not yet a decision: an arm delivery outside the other arm's scope is left out (ab-test_52, _219, _541, _596). B7 prompt items: the model records `test_requested`, `test_price`, `test_date`, `test_deadline` facts and rewrites arms, varied, held_fixed and finding (code text is a fallback). B7 verifier item: require the D13 sentence when `rationale_sentence` is set.
- Fixed in S09 (wording only): when nothing is funded in the pending ad's scope, the D13 sentence now says "revisit it once it settles and fund it only if it meets the ... limit" (case_13 ad_56; scored case_225 ad_72). With an ad funded there it still says "test it against the funded ad once it settles and switch only if ..." (case_19, case_26). In `comparisons.evidence_gap()`; test `test_rationale_sentence_when_nothing_is_funded`. Reruns (`scratch/b6_dev_fix.csv`, `scratch/b6_scored_fix.csv`): only those 2 rationales changed; every other column identical in all 28 dev and 500 scored rows; VALID.
- plan.md B6 "done when" names holdout cases case_32 and case_637; their samples stay closed until B8 (case_32 checked against plan.md's record values only).

- Decided in S08: D12 rank and fill; plan.md B5 updated; holdout rule recorded (no holdout case opened again before B8).
- required_wording fact shape (my choice in code, not yet a decision): one fact per ad the model checked, value true or false; when any ad is true, only true ads may be funded. B7 prompt item.
- Value guards (code, plan.md §0 line 10): net_value must be > 0; max_confirmed_outcomes needs at least 1 outcome. No dev case changes.
- Carried: 6 net_value cases need the unit_value fact (B7); case_636/637 counts (B7 prompt); get_performance size (B7 cost); README and evaluation/ placeholders (B8).
- OpenRouter spend so far: $0.000076 (1 call). S08 made no model calls.
