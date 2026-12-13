# Decisions

## D1. net_value formula (objective = `net_value`)

Decided in session S02 (explore), 2026-12-12. Derived from sample case_12 and checked against the sample output.

### Formula

```
net_value       = qualifying_outcomes × outcome_value_usd − spend_usd
net_value_per_$ = net_value / spend_usd        (ranks booking order only; not an output field)
```

| term | source |
|---|---|
| `outcome_value_usd` | request row, `sample_marketing_requests.csv` (case_12: `26.0`) |
| `qualifying_outcomes` | `outcome_reports.count` where `event = request.success_event` (case_12: `retained_eligible_playset_order`), stage `outcome`, `reported_on <= as_of` |
| `spend_usd` | `delivery_report.spend_usd` for the delivery |
| scope | `case_scopes` rows with `case_id = case_12` and `eligible = 1`: scope_46 (Northeast, cap $89), scope_101 (Midwest, cap $75). scope_41 and scope_102 (age 18–24, `eligible = 0`) are excluded. |
| secondary | latest `secondary_reports` row with `reported_on <= as_of` (2026-12-16); null numerator → `pending`, `meets_limit: null`. Limit: `playset_return_rate <= 13`. |

### case_12 check (all 8 rows match `sample_output.csv`)

| ad | scope | delivery (`delivery_report`) | n (`outcome_reports`) | spend | 26 × n − spend | sample value | secondary (`secondary_reports`) | rate % | meets_limit |
|---|---|---|---|---|---|---|---|---|---|
| ad_51 | scope_46 | delivery_185 | outcome-report_370 → 19 | 58 | 494 − 58 = 436 | 436.0 | secondary-report_206: 4/23 | 17.39 | false |
| ad_53 | scope_46 | delivery_186 | outcome-report_372 → 16 | 73 | 416 − 73 = 343 | 343.0 | secondary-report_207: 1/17 | 5.88 | true |
| ad_50 | scope_46 | delivery_188 | outcome-report_376 → 8 | 58 | 208 − 58 = 150 | 150.0 | secondary-report_210: 1/9 | 11.11 | true |
| ad_53 | scope_101 | delivery_194 | outcome-report_388 → 15 | 61 | 390 − 61 = 329 | 329.0 | secondary-report_216: 1/16 | 6.25 | true |
| ad_52 | scope_101 | delivery_195 | outcome-report_390 → 13 | 72 | 338 − 72 = 266 | 266.0 | secondary-report_217: pending, settles 2026-12-17 | null | null |
| ad_50 | scope_101 | delivery_196 | outcome-report_392 → 8 | 76 | 208 − 76 = 132 | 132.0 | secondary-report_219: 1/9 | 11.11 | true |
| ad_52 | scope_46 | delivery_187 | outcome-report_374 → 12 | 80 | 312 − 80 = 232 | 232.0 | secondary-report_208: pending, settles 2026-12-17 | null | null |
| ad_51 | scope_101 | delivery_193 | outcome-report_386 → 18 | 76 | 468 − 76 = 392 | 392.0 | secondary-report_215: 4/22 | 18.18 | false |

Ignored because reported after `as_of` (2026-12-16): secondary-report_209 (0/13, delivery_187) and secondary-report_218 (0/14, delivery_195), both reported 2026-12-17.

### How the sample turns these values into the allocation

1. Winner per scope = highest `net_value` among rows with `meets_limit = true`: ad_53 in both scopes (ad_51 is higher but fails; ad_52 is pending).
2. Booking order = higher `net_value_per_$` first: Midwest 329 / 61 = **$5.39**, Northeast 343 / 73 = **$4.70**.
3. Fill in that order up to each scope cap (`case_scopes.max_spend_usd`): scope_101 gets $75 (its cap), scope_46 gets the remaining $50 (below its $89 cap). `unallocated_budget_usd` = 0.

Sample output: `allocations_json` = ad_53/scope_101 $75, ad_53/scope_46 $50. Rationale: "Book the Midwest first … more per dollar of spend ($5.39 versus $4.70)."

### Cross-check and open question

- The same formula reproduces all 8 decision_metrics rows of the other net_value sample, case_27 (`outcome_value_usd` = 42).
- **Open:** neither sample has `incentive_cost_usd`. In `marketing_requests.csv`, 10 net_value rows have `incentive_cost_usd` set, and 6 net_value rows have neither value column set (their per-unit values are only in the question text, e.g. case_36). How these two cases enter the formula is not yet verified against any sample.

Scripts: `scratch/trace_case.py` (record dump), `scratch/check_net_value.py` (formula check).

## D2. Video frame tool

Decided in session S03 (plan), 2026-12-12. I picked it from three options (imageio-ffmpeg, opencv-python-headless, segments only).

**My decision:** use `imageio-ffmpeg`. It is a pip package with its own ffmpeg binary, so a clean clone works with no system install (this Mac has no ffmpeg, cv2 or PyAV). Pull one frame at each segment boundary and send the frames to the model as images, only when the question asks about a video opening or shot.

- Example: sample case_34, ad_13 (`media/starbucks/scheduled-pickup-1094349916323568.mp4`), delivery_520. Frames at 0 s, 3 s, 4 s and 7.8 s, from video-segment_443, _444, _473 and _474. The worked answer cites video-segment_473 (00:04–00:07.8, 29 CTA clicks from 549 starts).
- Timestamps in the output come from the segment bounds; frames are only for describing what is on screen.

**Changed in session S10 (b7-agent), 2026-12-13, at my request: frames at segment midpoints, not boundaries.** In the first B7 run the model said video-segment_473 (00:04–00:07.8) shows the "Order ahead in the app" phone shot. The frame at exactly 4.0 s still shows that shot; the segment itself is the pickup-time selector ("Pick the time that works for you", seen at 6.0 s), as the sample says. A frame at a segment's start can still show the previous shot.

- Now: one frame at (start + end) / 2 of each segment, labelled for the model with the segment ID and bounds. ad_13 (delivery_520): 1.5 s (video-segment_443, 0–3 s), 3.5 s (_444, 3–4 s), 5.9 s (_473, 4–7.8 s), 8.902 s (_474, 7.8–10.005 s). A video with no segment rows still gets 0 s and its midpoint. Timestamps in the output still come from the segment bounds (verifier rule C3).
- Where it lives: `tools.Tools._images()`; label in `agent._image_label()`; prompt line in `prompts/agent_system.md`. Test: `test_ad_13_frames_at_segment_midpoints` (test_tools.py).
- Check (S10): case_34 rerun (run `s10-b7-case34-mid`): the model now calls the 4–7.8 s scene the pickup-time selector and the 0–3 s opening "Coffee break? We've got you." (both checked against the frames at 1.5 s and 5.9 s); verifier ok on the first try; decision exact, comparisons 1/1, evidence recall 7/8 (video-segment_444 left out).

## D3. Tie rule

Decided in session S03 (plan), 2026-12-12. I picked it from three options (lower secondary rate, more outcomes then ad_id, split the scope cap).

**My decision:** when two passing ads tie exactly on the primary metric in one scope, the ad with the lower secondary rate wins (more room under the limit). For a `>=` limit, the higher rate wins. If they are still tied: more qualifying outcomes, then the lower ad_id. The tie rule runs after eligibility, the secondary limit and any wording the question requires.

- Example: case_326 scope_1240. ad_58 and ad_61 both cost $4.81 per cross-post (45 each on $216.54, outcome-report_4582 and outcome-report_4584). ad_61 wins at 8.20% (secondary-report_2219) over ad_58 at 9.68% (secondary-report_2218).
- case_599 still picks ad_58, because its required wording (calendar-first, no checklist) removes ad_61 before the tie rule.
- No sample has an exact tie, so this rule has no worked-answer check.
- case_43 has no cost tie (ad_41 $4.15, ad_42 $7.54). Its only tie is a date tie: outcome-report_1643 is dated exactly on as_of (2026-03-24). The samples count such reports (ab-test_32, secondary-report_581, ad-limit_01), so the cutoff is inclusive.

## D4. Pending rule

Decided in session S03 (plan), 2026-12-12. I picked it from three options (never fund and report pending, never fund and ignore question bounds, fund if it settles by the deadline).

**My decision:** never fund an ad whose primary or secondary result is pending at as_of. Report it with status `pending`, value `null` and `meets_limit: null`. A result that settles after as_of is never used, even if it settles before the deadline. If the question itself gives a bound for the pending result, decide on the worst case and say so in the finding.

- Example: case_01 Seattle ad_12, secondary-report_04 pending (settles 2026-06-08, after as_of 2026-06-05). secondary-report_05 (0/28, reported 2026-06-08) is ignored.
- Example: case_58 ad_184, outcome-report_5213 pending (settles 2026-09-01, after the 2026-08-31 deadline). ad_131 is funded instead.
- Question bound: case_642 ad_191, secondary-report_2494 pending. The question gives 0 of 98 adjudicated plus 2 unresolved on a fixed 100, so the worst case is 2% (meets ≤ 2%).
- Status label for a question bound: `projected`, not `confirmed`, because the result has not settled by the cutoff. case_642 ad_191 secondary: value 2, status `projected`, meets_limit true. The finding says it is the worst case of 0 to 2 misroutes in 100.
- Matches the samples: in all 64 pending rows meets_limit is null, and no sample funds a pending ad.

**Confirmed in session S07 (b4-metrics), 2026-12-13, option A of three (A keep D4, B also ignore question bounds, C hold money for results that settle by the deadline). In my words:** If a result is not ready by as_of, I do not count it and I do not fund that ad, even if it arrives before the deadline, because on the day we decide we cannot know it. The only exception is when the question gives a worst case that still meets the limit. So in case_58, ad_131 gets the $120.

- Where it lives (B4): `metrics.decision_row()`. A pending primary gives value `null`, status `pending`, `qualifying_outcomes` `null`. A pending secondary gives `meets_limit: null`, unless a `secondary_bound` question fact covers that ad and scope; then the value is the worst case, status `projected`.
- Dev check (S07): case_01 ad_12 scope_29 (Seattle). delivery_04 $90, outcome-report_08 9 orders → $10.00 confirmed; secondary-report_04 pending (denominator 28, settles 2026-06-08), secondary-report_05 (0/28, reported 2026-06-08) hidden. Our row: secondary value null, status pending, meets_limit null, the same as the sample. Hand check: `sqlite3 -readonly` on dataset/secondary_reports.sqlite with a `reported_on <= '2026-06-05'` column shows 04 visible, 05 not.

## D5. Runtime model

*Replaced by D17: the runtime model is now `anthropic/claude-haiku-5.5`. Kept for the record.*

Decided in session S03 (plan), 2026-12-12.

**My decision:** the agent runs on `anthropic/claude-sonnet-5.5` through OpenRouter. The model ID comes from `OPENROUTER_MODEL` and the key from `OPENROUTER_API_KEY`, both in the git-ignored `.env`. Price for the usage report: $2 per million input tokens and $10 per million output tokens.

**Changed in session S11 (b8-evaluator), 2026-12-13, my decision: `anthropic/claude-haiku-5.5`, for cost.** I set it in `.env`. Prices (USD per million tokens): input $0.10, output $0.50, cache reads $0.01, cache writes $0.125. The input and output prices were checked against OpenRouter's cost on the first call (18 + 4 tokens = $0.0000038); the cache prices against every call of the case_34 run (ours equals OpenRouter's). `llm.PRICES` now holds one row per model (Sonnet kept); a model with no row gets no own cost, only OpenRouter's.

- Preflight (S11): the coding session's shell still had the Sonnet ID from session start, and `llm.load_env()` does not override a set variable, so runs were started with `OPENROUTER_MODEL=anthropic/claude-haiku-5.5` in front; `main.py` now prints the model at the start of a run. `temperature: 0`, tool calls, image input (case_34 frames) and prompt caching all work on Haiku.
- Quality gate (S11, run `s11-haiku-samples37`, all 37 samples): dev decision exact 27/28 (case_17, the required_wording rule, the same miss Sonnet had once), holdout 9/9, metric fields 270/270, comparisons 9/9, evidence recall 98.1% dev / 95.9% holdout, 0 fallbacks. $0.1722 for 37 cases ($0.0047 per case; Sonnet: $0.053-0.066).
- A partial Sonnet full run (78 cases saved, $3.50) was moved aside to `.cache/runs/s11-full-500-sonnet-partial` and `.cache/traces/s11-full-500-sonnet-partial`, so the submitted run uses one model.

## D6. Incentive formula (net_value with incentive_cost_usd)

Decided in session S07 (b4-metrics), 2026-12-13. Written from plan.md §6 and the question text that all 10 incentive cases share (case_59, case_145, case_245, case_282, case_291, case_343, case_346, case_470, case_518, case_626).

**My decision, in my words:** When a case has an incentive cost, I estimate how many orders the reservation price would buy, using the ad's past spend and orders, and round down. Each order earns the contribution minus the incentive. Then I subtract the reservation price. I fund at most one ad, only if the result is above zero and its secondary result is settled and passes.

```
net = floor(P × n / spend) × (c − incentive) − P
```

- P = reservation price = the in-force ad limit's max_spend_usd for that ad and scope (equal to budget_usd in all 10). c = signed contribution per order from that limit's reason ("Contribution is $9.20 per qualifying order"). n and spend = the ad's own visible delivery.
- Example: case_59 ad_101: floor(135 × 160 / 1024.2) = floor(21.09) = 21; 21 × (9.20 − 0.55) − 135 = **46.65** (ad-limit_737, outcome-report_1668). ad_102: floor(28.998) = 28; 28 × (6.30 − 0.55) − 135 = **26.00** (ad-limit_739, outcome-report_1666). ad_101 is funded $135 (B5).
- Primary status is `projected` (my S07 decision): the value comes from an estimate of future orders, not from a settled result.
- Where it lives: the value in `metrics.primary_metric()` (test `test_case_59_incentive_formula`; `round` instead of `floor` makes it fail). "At most one, only if > 0, secondary settled and passing" is allocation, B5.

## D7. B1 baseline and run command

Decided in session S04 (b1-skeleton), 2026-12-13. I picked it from three options (empty stub, data stub, naive cheapest-ad baseline). D6 stays reserved for the incentive formula (plan.md T16, §6).

**My decision:** option 2, the data stub. Every row spends nothing (`allocations_json` `[]`, `unallocated_budget_usd` = `budget_usd`), but `main.py` loads each case's records through `data.visible()` and writes the visible counts into the rationale. Plus one check: case_50 must count 2 ad limits, not 3, because ad-limit_11 was reported after as_of. My reason: B1 tests the date filter early, and it still spends nothing.

- Run command, from the repo root: `.venv/bin/python code/main.py` (all 500 scored rows) or `--cases case_50,case_01` (scored or sample IDs). `--check` runs the date-filter checks.
- The case_50 check: ad-limit_09 ($91, 2026-01-22) and ad-limit_10 ($47, 2026-01-26) are visible; ad-limit_11 ($42, reported 2026-01-28) is not; ad-limit_10 is in force. In `main.py --check` and `code/tests/test_data.py`.
- Proof the check bites: with the date filter switched off, `--check` gives 3 limits and ad-limit_11 in force, and exits 1.
- Dev evidence (not a score; the baseline spends nothing): in 25 of the 28 dev cases the filter hides at least one secondary report. case_01: secondary-report_05 (0/28, reported 2026-06-08, after as_of 2026-06-05) is hidden, so ad_12 Seattle stays on secondary-report_04 (pending, settles 2026-06-08); the sample reports it `pending`, `meets_limit: null`. case_12: secondary-report_209 and _218 (0/13, 0/14, reported 2026-12-17, after as_of 2026-12-16) are hidden; the sample reports ad_52 in scope_46 and scope_101 as `pending`.

Also added in S04 at my request (not in plan.md B1):
- `code/validate.py`: checks an output CSV against dataset/output_json.md (header, LF, case IDs in input order, compact JSON, required fields and status values, budget balance). It accepts all 37 samples.
- `code/llm.py`: OpenRouter client (stdlib) with the token ledger plan.md puts in agent.py. One JSON line per call in `.cache/ledger.jsonl`, priced with D5. The key is never written. One test call made (`--ping`): 18 + 4 tokens, $0.000076, matching OpenRouter's own cost.
- `code/tests/`: 37 unittest tests, no network, run with `.venv/bin/python -m unittest discover -s code/tests -t code`.

## D8. Headline score

Decided in session S05 (b2-scorer), 2026-12-13. I picked it from three options (allocation exact match, decision-metric agreement, allocation pair F1).

**My decision:** I watch allocation exact match, because the client pays for the right split. In B3 and B4 I also check metric values and pass or fail results.

- In `code/evaluate.py` this is `decision_exact`: allocations (ad, scope, USD) and `unallocated_budget_usd` both exactly right, per case, on dev. Printed first and marked HEADLINE; the other metrics explain a miss.
- Metric values and pass or fail results = `metric_primary_value`, `metric_secondary_value`, `metric_meets_limit` (and the two status fields).
- Baseline (B1 stub, `scratch/stub_samples.csv`): dev 2/28 (case_13 and case_34, whose samples also fund nothing), holdout 0/9. Every other metric 0%.

## D9. Report snapshot rule (dated on as_of, several snapshots)

Decided in session S06 (b3-tools), 2026-12-13. I picked option A from three (A inclusive cutoff + latest snapshot wins, B strict cutoff, C A plus a same-day tie-break). I accepted the agent's recommendation; the reasons below are the agent's, not yet in my words.

**My decision:** a report dated exactly on as_of counts (`<=`). When one delivery has several visible snapshots of the same event or metric, the one with the latest reported_on wins, even if an earlier one was pending.

- Example: case_43 delivery_820. outcome-report_1642 (pending, reported 2026-03-21, settles 2026-03-23) and outcome-report_1643 (20, "final unique qualifying outcomes", reported 2026-03-24 = as_of). 1643 wins, so ad_41 has 20 outcomes.
- Why: the samples count reports dated on as_of (ab-test_32, secondary-report_581, ad-limit_01). Option B would leave ad_41 pending and fund nothing, against them.
- No same-day tie-break needed: outcome_reports and secondary_reports have `UNIQUE (delivery_id, event|metric, reported_on)`, so two snapshots cannot share a date.
- Where it lives: `tools._snapshot()`, used by `Tools.get_performance()` for both outcome and secondary rows; the earlier snapshots are listed in `earlier_snapshots`. Test: `test_case_43_snapshot_on_as_of_wins`; a strict cutoff (`<`) makes it fail.
- Dev check (S06): case_01 secondary-report_04 (pending, reported 2026-06-05 = as_of) is visible and is the latest snapshot for delivery_04; secondary-report_05 (0/28, 2026-06-08) is not. The sample reports ad_12 Seattle `pending`, `meets_limit: null`, which agrees.

## D10. Ad-limit date rule

Decided in session S06 (b3-tools), 2026-12-13. I picked option A from three (A both dates, B reported_on only, C effective_on only). I accepted the agent's recommendation; the reasons below are the agent's, not yet in my words.

**My decision:** an ad limit is in force only if `reported_on <= as_of` AND `effective_on <= as_of`. Among those, per (scope, ad), the latest effective_on wins. This is plan.md N1, already in `data.py` (`ad_limits`, `limits_in_force`).

- Example: case_50 (as_of 2026-01-27). ad-limit_11 ($42, reported and effective 2026-01-28) is not known yet; ad-limit_10 ($47, 2026-01-26) is in force over ad-limit_09 ($91, 2026-01-22).
- Example: case_62. ad-limit_139 ($125) was reported 2026-10-07 but starts 2026-10-11, so it is not in force; ad-limit_140 ($62) caps ad_136.
- Why not B: it would apply a limit that has not started (case_62). Why not C: it would use a limit nobody knew about at as_of. All three give $47 for case_50.
- Where it lives: `data.Dataset.ad_limits()` / `limits_in_force()`, returned by `Tools.get_limits()` with the full reason text, `replaces` (older visible limits) and `blocks` ($0 or 0 capacity). Tests: `test_case_50_limit_in_force`, `test_case_62_blocking_and_not_yet_effective`.
- Dev check (S06): case_01 ad-limit_01 ($55, ad_12 in scope_110) is reported and effective on as_of 2026-06-05, so it is in force; the sample books ad_12 Boston at exactly $55.

## D11. Counts in the secondary metric

Decided in session S07 (b4-metrics), 2026-12-13. I picked it from two options (always include, include only when asked).

**My decision, in my words:** Include numerator and denominator only when the question asks for counts. That matches the samples and plan.md.

- How: the model records a `report_counts` question fact with a verbatim quote; only then does `metrics.decision_row()` keep `numerator` and `denominator` in the secondary object. They stay in `metric_basis` either way, for findings and evidence. Test: `test_counts_only_when_question_asks`.
- Samples: only case_636 and case_637 show counts (4 of 270 rows). Their questions do not say "counts" in plain words ("how much room remains above the experiment's minimum", "calculate the shortfall"), so this is a B7 prompt item. The evaluator ignores these keys, so there is no score effect.

## D12. Ranking and split when several ads pass

Decided in session S08 (b5-allocation), 2026-12-13. I picked option A from three (A rank all passing ads and fill caps in order, B one winner per scope, C split in proportion to efficiency).

**My decision, in my words:** Rank all ads that pass and fill the best one first. When it reaches its limit, give the rest of that area to the next passing ad. I choose it because it matches the dev cases case_01, case_12 and case_26.

- "Pass" = eligible scope, primary confirmed or projected, `meets_limit` true, and not removed by a question fact (D4: pending is never funded).
- Room for one (ad, scope) = the smallest of: what is left of the scope cap (none if NULL, N5), the ad limit in force (D10; a $0 limit or 0 capacity blocks), and what is left of the budget.
- Ranking = efficiency, compared exactly: lowest cost per outcome; highest net value per dollar (D1 step 2); most outcomes per dollar for max_confirmed_outcomes. Exact ties: D3.
- Incentive cases (D6): at most one booking, the best ad with net > 0 whose secondary is settled and passes.
- Dev examples:
  - case_01: Seattle ad_13 ($6.00, 3.33%) gets $110 (scope_29 cap); Boston ad_12 ($9.00, 4%) gets $55 (ad-limit_01); $15 stays unallocated, because ad_13 fails in Boston (12%) and Seattle ad_12 is pending.
  - case_12: ad_53 Midwest $75 ($5.39 per dollar, scope_101 cap), then ad_53 Northeast $50 ($4.70, budget runs out).
  - case_26: Florida ad_120 ($4.50) stops at $25 (ad-limit_06), California ad_120 ($4.82) takes $87 (scope_113 cap), then Florida ad_117 ($7.11) fills $50 of the rest of the Florida $105 cap. Option B would leave that $50 unspent.
- Where it lives: `allocate.book()`. Each booking records what stopped it (budget, scope cap or ad limit ID). Tests: `code/tests/test_allocate.py` (21). Mutation checks: one winner per scope fails 3 tests; ignoring ad limits fails 6.
- Dev check (S08): case_26 hand check from the repo root, read-only. Each line is one query; as_of is 2026-07-23.
  ```
  sqlite3 -readonly -header -column dataset/case_scopes.sqlite "SELECT scope_id, region, eligible, max_spend_usd FROM case_scopes WHERE case_id = 'case_26' ORDER BY scope_id;"
  sqlite3 -readonly -header -column dataset/ad_limits.sqlite "SELECT limit_id, scope_id, ad_id, max_spend_usd, effective_on, reported_on FROM ad_limits WHERE scope_id IN ('scope_70','scope_113') AND reported_on <= '2026-07-23' AND effective_on <= '2026-07-23';"
  sqlite3 -readonly -header -column dataset/delivery_report.sqlite "SELECT delivery_id, scope_id, ad_id, spend_usd FROM delivery_report WHERE scope_id IN ('scope_70','scope_113') ORDER BY scope_id, ad_id;"
  sqlite3 -readonly -header -column dataset/outcome_reports.sqlite "SELECT report_id, delivery_id, count, reported_on, settles_on FROM outcome_reports WHERE delivery_id IN ('delivery_421','delivery_422','delivery_423','delivery_424','delivery_429','delivery_430','delivery_431','delivery_432') AND stage = 'outcome' AND reported_on <= '2026-07-23' ORDER BY delivery_id, reported_on;"
  sqlite3 -readonly -header -column dataset/secondary_reports.sqlite "SELECT report_id, delivery_id, metric, numerator, denominator, ROUND(100.0 * numerator / denominator, 2) AS rate_pct, reported_on, settles_on FROM secondary_reports WHERE delivery_id IN ('delivery_421','delivery_422','delivery_423','delivery_424','delivery_429','delivery_430','delivery_431','delivery_432') AND metric = 'soundgear_clips_return_rate' ORDER BY delivery_id, reported_on;"
  ```
  The last query has no date filter on purpose: it shows secondary-report_473 and _482 (0/15, reported 2026-07-24, after as_of), which must be ignored, so ad_117 California and ad_118 Florida stay pending (D4). Cost = spend / count: ad_120 FL 72/16 = 4.50, ad_120 CA 82/17 = 4.82, ad_118 CA 56/11 = 5.09, ad_117 FL 64/9 = 7.11 (ad_121 is cheaper but fails at 18.18% and 17.39%). Fill $162: 25 (ad-limit_06) + 87 (CA cap) + 0 (CA cap used) + 50 (budget left; FL cap has $80 left) = 162. The sample books the same.
- Scores (S08): dev decision exact 28/28; holdout 9/9, scored once at my request after the code was final, with no change after seeing it.
- **Holdout note.** While checking which samples fund two ads in one scope (S08), the agent saw the sample allocation of holdout case_16 (ad_70 and ad_69 both funded in scope_93). It agreed with option A but was not a reason for it. From here on, no holdout case is opened to choose or tune a rule; holdout is scored once, after dev is frozen (plan.md B8).

## D13. When to propose a test

Decided in session S09 (b6-comparisons), 2026-12-13. I picked option A from three (A propose only when the question asks and show it even if it does not fit, B drop the row when it does not fit, C propose whenever more evidence could change the plan), with one addition.

**My decision, in my words:** Propose a test row only when the question asks for one, and show it even if it does not fit the budget. One addition: when the question does not ask but more evidence could change the plan, say in one sentence of the rationale what to test. This follows the samples and the problem statement.

- **Sentence rule (the addition).** No proposed row then; one rationale sentence instead, starting "More evidence could change this plan:". It is written when (1) a client ad in an eligible scope has a pending primary or secondary and could still change the booking: its scope has room and money is left, or its primary is pending, or its confirmed primary beats an ad funded in that scope; or else (2) a visible completed test changed more than one element. At most one sentence; a pending ad goes first. When the question asks for a test, the proposed row says it and there is no sentence.
  - case_26: ad_118 Florida (scope_70) has its return rate pending until 2026-07-24 (secondary-report_481) and costs $4.29 per order (delivery_431, outcome-report_862) against $7.11 for ad_117, which is funded $50 there, so the sentence names ad_118.
  - case_12: ad_52 is pending in both scopes, but its net value per dollar is below ad_53's in both and no money is left, so no sentence. case_01 Seattle ad_12 is the same: $10 against ad_13's $6 and the scope is full.
- **A test request.** In B7 the model records a `test_requested` fact (true or false, with a quote). The code-only run uses keywords: test, tests, testable, experiment, follow-up, A/B; not "stress-test" (case_08), "test mode"/"test-mode" (case_24) or "test whether" (case_28, a recount). Dev: agrees with the samples on 28/28. Scored: 172 of 500 ask.
- **Not fitting still gets a row.** case_88: the row is written with fits_budget false; the rollout is unchanged (ad_01 $81, ad_05 $68, $17 unallocated). The test never changes allocations or unallocated_budget_usd (problem_statement.md).
- **Cost and timing (T15, N9).** Code only, in `comparisons.test_feasibility()`, from three question facts whose numbers must be written in their verbatim quote: `test_price` {per_arm_usd, arms, one_time_usd}, `test_date` {start_on, sample_per_arm, per_day_per_arm, review_days, available_per_arm}, `test_deadline` (date the result is needed). Cost = arms × per arm + one-time fees. Available = unallocated_budget_usd. Delivery days = ceil(sample ÷ per day). Result = start (day 0) + delivery days + review days. fits_deadline = result ≤ deadline and enough recipients per arm; it is written only when the request gives a deadline.
  - case_88 (ad-limit_13): 2 × $22 + $6 = $50 > $17, so fits_budget false. Start 2026-01-28 + ceil(15 ÷ 18) = 1 + 2 = 2026-01-31 ≤ 2026-01-31, and 15 ≤ 34 per arm, so fits_deadline true.
  - case_50 (ad-limit_10): the same $50 ≤ $51 left, so both true.
- **Analyzed rows.** One per ab_tests comparison visible at as_of. Each arm is read like a decision row (B4 rules, D4 pending), pooled when its deliveries are the same ad in one scope (N8, case_58 delivery_698 + 699). `varied` lists every change sentence; "changed in both A and B" counts as two (T14: ab-test_32 cup composition and flavor; ab-test_438 opening line and CTA).
- Where it lives: `code/comparisons.py`; `Tools.compute_plan()` returns `comparisons`, `comparison_basis` and `rationale_sentence`. Tests: `code/tests/test_comparisons.py` (19). Mutation checks, each fails at least one test: round instead of ceil, strict `<` deadline, fee left out, always propose, pooling the out-of-cohort delivery, crediting a multi-element test.
- Dev check (S09), the sentence rule against the samples. 10 dev rows changed in B6: 5 got comparisons (case_01, case_30, case_33, case_34, case_636) and 5 got the sentence (case_09, case_11, case_13, case_19, case_26). No allocation, unallocated amount or metric changed. In case_13 and case_19 the sample rationale names the same pending ad as our sentence ("Revisit ad_56 once its Jan 20 report lands"; "Ad_84 would be cheaper at $3.18 versus $3.45 ... its substitution report is due Jul 8"). The evaluator does not score rationales.
- case_19 hand check from the repo root, read-only; as_of 2026-07-07. Atlanta scope_74 (cap $81) is the only eligible scope with room; Chicago scope_28 has a $0 cap. ad_82 costs 69 / 20 = $3.45 and passes at 1/21 = 4.76% (≤ 7), so it gets $81. ad_84 costs 54 / 17 = $3.18, cheaper, but secondary-report_338 is pending until 2026-07-08; secondary-report_339 (0/18) is reported 2026-07-08, after as_of, and is ignored (D4). That cheaper pending ad is the sentence.
  ```
  sqlite3 -readonly -header -column dataset/case_scopes.sqlite "SELECT scope_id, region, eligible, max_spend_usd FROM case_scopes WHERE case_id = 'case_19' ORDER BY scope_id;"
  sqlite3 -readonly -header -column dataset/delivery_report.sqlite "SELECT delivery_id, ad_id, scope_id, spend_usd FROM delivery_report WHERE scope_id = 'scope_74' ORDER BY delivery_id;"
  sqlite3 -readonly -header -column dataset/outcome_reports.sqlite "SELECT report_id, delivery_id, count, reported_on, settles_on FROM outcome_reports WHERE delivery_id IN ('delivery_301','delivery_302','delivery_303','delivery_304') AND stage = 'outcome' AND event = 'fulfilled_eligible_first_grocery_order' AND reported_on <= '2026-07-07' ORDER BY delivery_id;"
  sqlite3 -readonly -header -column dataset/secondary_reports.sqlite "SELECT report_id, delivery_id, numerator, denominator, ROUND(100.0 * numerator / denominator, 2) AS rate_pct, reported_on, settles_on FROM secondary_reports WHERE delivery_id IN ('delivery_301','delivery_302','delivery_303','delivery_304') AND metric = 'substitution_rate' ORDER BY delivery_id, reported_on;"
  ```
  The last query has no date filter on purpose, so secondary-report_339 shows; it must be ignored.
- Agent's choice, not yet a decision (S09): when one arm has a delivery in a scope the other arm did not run in, that delivery is left out and named in the finding. 4 scored cases: ab-test_52 delivery_623, ab-test_219 delivery_541, ab-test_541 delivery_713 and ab-test_596 delivery_579, each in an "Open prospecting outside the assigned eligibility cohort" scope. In case_52 that turns the treatment into $8.80 per purchase (delivery_622 alone) against the control's $7.34.

## plan.md §0: why I kept these lines

Recorded in session S03 (plan), 2026-12-12. I did not write lines 8, 9 and 10 of §0 myself; they came from a draft and I kept them. My reasons, in my words (lightly edited for record IDs):

**Line 8, "does not fund pending results unless the question gives a safe worst case".** If I say "never fund pending results", that is wrong for case_642. The result there is not final yet. But we know 98 payments were checked and none went to the wrong place. Only 2 are left. Even if both are wrong, that is 2 out of 100, or 2%. The limit is 2%, so it passes. So we can give money to ad_191, and we mark the number as projected, because it is not final. In case_643, 1 payment already went wrong. With 2 more it could be 3%. That is over the limit, so that ad gets no money. (Records: secondary-report_2494 for case_642, secondary-report_2497 for case_643; see D4.)

**Line 9, the case_50 trap.** I kept it because I checked case_50 by hand: I ran the ad limit query in my terminal. It is also easy to explain. We decide on January 27. The $42 limit was reported on January 28, so we could not know it yet. That is why we use the $47 limit. It shows the most important rule: do not use information from the future. (Records: ad-limit_11 $42 reported and effective 2026-01-28; ad-limit_10 $47 applies. The full rule also needs effective_on ≤ as_of, as case_62 ad-limit_139 shows; see plan.md N1.)

**Line 10, "money without evidence stays unspent".** We cannot always put all the money on the best ad, because a city or an ad can have a spending limit. In case_50 we have $166. The New York ad can take only $47, and Chicago can take only $68. That is $115, so $51 stays unspent. Spending it anyway would break a limit or rest on a guess. The task also says to leave money unspent when we cannot support it, and to explain what would change the plan. (Records: ad-limit_10 for ad_01 in scope_287; scope_288 cap $68 for ad_05; problem_statement.md: "Leave unsupported spending unallocated and explain what would change the plan.")

## D14. What the model decides and what code decides (B7)

Decided in session S10 (b7-agent), 2026-12-13. I picked option A from three (A model writes text and code writes every number, B model drafts the whole row and the verifier rejects any number that differs, C model records facts only and code writes all text from templates). I accepted the agent's recommendation; the reasons below are the agent's, not yet in my words.

**My decision:** the runtime model records question facts (each with a verbatim quote) and writes only text: creative recommendations, the words of comparisons (analyzed: varied, held_fixed, finding; proposed: arms, varied, held_fixed, decision_rule), evidence notes and the rationale. Code inserts allocations, unallocated budget, decision metrics, comparison IDs, arm IDs and the test cost and fits fields from `compute_plan()`. The model cannot add or drop a comparison row or set a number field.

- Why: the numbers are already right in code (dev decision exact 28/28), so the model copying them would only add tokens and retries (option B). Option C would leave evidence notes and client-facing text to templates.
- Gate: `verify.verify_draft()` (the function to trace). Each error starts with its rule ID: S1 schema; R1 every source_id and record ID visible to the case at as_of; R2 every number in the text is a record or computed value, or a ratio, percent, difference or sum of two of them; C1 client ad or null; C2 no claim about a missing element (T7); C3 timestamps on visible segment bounds; C4 quoted copy is in that ad's copy or CTA (T18); K1 no new comparison rows; K2 every changed element listed (T14); K3 decision_rule names the secondary limit; T1 the D13 sentence word for word; T2 what would change the plan when money is unallocated or a result is pending; T3 at most 6 sentences and 900 characters. One retry with the errors; then the code-only row (with the facts the code accepted).
- Example: case_01 with "secondary-report_05" in the evidence is rejected by R1 (reported 2026-06-08, after as_of 2026-06-05); "$7.25 per order" is rejected by R2; the worked sample text plus one "would change the plan" sentence passes.
- Calibration (S10): on the 28 dev sample texts, R1, R2, C1-C4 and K1-K3 reject nothing; only T2 fires (25 of 28), because the samples rarely say what would change the plan and plan.md B7 asks for it.
- Where it lives: `code/agent.py` (`run_case`, `build_row`, `merge_comparisons`, `code_row`), `code/verify.py`, `code/prompts/agent_system.md`. Tests: `code/tests/test_verify.py` (14), `code/tests/test_agent.py` (7, fake model, no network). Mutation checks: switching off R2, switching off T2, or letting the merge copy every model key each fail 2 tests.
- Dev check (S10, 5 cases, run `s10-b7-dev5`): decision exact 5/5, metric fields 31/31, comparisons 3/3, the same as the code-only run; evidence recall 51/88 (code-only 0/88). Verifier accepted all 5 on the first try, no fallback.

## D15. What counts as a fail in the evaluator (B8)

Decided in session S11 (b8-evaluator), 2026-12-13. I picked option 1 of three (1 hard limits only, 2 hard limits plus code fallback, 3 any finding). I accepted the agent's recommendation; the reasons below are the agent's, not yet in my words.

**My decision:** a scored case FAILS only when a hard rule breaks. A code fallback, a verifier retry or a soft finding is a WARN.

- Hard rules (FAIL): C1 the row parses; E1 no cited record was reported after as_of; E2 every cited ID belongs to the case (its scopes, its campaign and brief, the campaign's ads, their deliveries and reports, or a delivery the question names); D1 allocations + unallocated = budget; D2 only eligible scopes of the case and client ads; D3 scope caps; D4 the ad limit in force (reported and effective by as_of, latest effective wins; $0 or 0 capacity blocks); D5 every funded ad has a settled primary and a settled secondary within the limit (integer compare, operator honored), or a question worst case that meets it (D4).
- Soft checks (WARN): E3 the trace shows the brief, scopes, performance, limits and compute_plan tools; R1 confirmed metric values and meets_limit recomputed from the raw rows; R2 a proposed test's decision rule names the limit, and priced tests carry cost, available and fits fields with available = unallocated; D6 unallocated money comes with what would change the plan; V1 the verifier accepted the first draft.
- Why: the fallback row is the code's plan, which already passes every hard rule (all 500 code-only rows: 0 FAIL); calling it a fail would mix "the plan is wrong" with "the model's text was rejected".
- Where it lives: `evaluate.review_case()` (the function to trace), with its own read-only SQL (`evaluate.Raw`), never data.py, metrics.py or allocate.py. Entry point `code/evaluation/main.py` writes `evaluation/evaluation.md` and `evaluation/usage_report.md`. Tests: `code/tests/test_review.py` (20), one per hard rule on a code row broken on purpose (case_50 ad-limit_10 $48; ad-limit_11 cited; case_38 scope_330; case_37 scope_656 cap; case_62 ad-limit_138; case_58 ad_184 pending; case_76 ad_21 under `>= 88`; case_642 projected vs pending). Mutation checks, each fails a test: ignoring effective_on, treating reports after as_of as visible, ignoring the `>=` operator, not checking a pending primary, not checking scope caps, not allowing the case's own campaign.
- Example (S11): the first evaluator run on the full output gave 9 FAILs, all E2 on the case's own campaign ID (the brief, e.g. case_85 citing campaign_21). That was an evaluator bug, fixed (the case's campaign is visible) with a test; no output row changed. After the fix: 0 FAIL.

## D16. When a required wording removes an ad (S11 fix)

Decided in session S11, 2026-12-13, by me (my words: "apply it only when the question makes that wording a condition for funding the current rollout, and only to the ads and scopes it names. A wording requirement for a future test must not remove any ad from today's plan.").

- `required_wording` facts now carry `applies_to`: "rollout" or "test" (the tool refuses a fact without it). Only a rollout fact with value false removes an ad, and only that ad in that fact's scope (every scope if it names none). A true fact no longer removes the ads without one (the S08 "only true ads fundable" rule is gone).
- Code guard: a rollout fact whose quote sits in a question sentence that asks for a test (D13 words) is refused (case_50 "IKEA wants a New York City test that surfaces ...").
- A newer check of the same ad, scope and use replaces the earlier one (case_303 and case_536 recorded an ad false, then true).
- The same session's turn fixed two more gaps found while checking: unit_value sent as text ("22") is read as a number, and a missing question value is said in the rationale (`missing_value_sentence`, verifier T4); a secondary_bound must write its failure count and base in the quote (16 full-run cases had one built from a sentence with no counts).
- Checked on Haiku: case_50 leaves $51, case_326 ad_61, case_599 ad_58, case_36 ad_09 $125, case_158 ad_123, case_569 ad_51, case_642/643 as traced; dev 28/28 in three runs. Holdout not run.

## D17. Runtime model: Claude Haiku 5.5 (replaces D5)

Decided in session S11 (b8-evaluator), 2026-12-13, by me.

**My decision:** the runtime model is `anthropic/claude-haiku-5.5` on OpenRouter. The model ID comes from `OPENROUTER_MODEL` and the key from `OPENROUTER_API_KEY`, both in the git-ignored `.env`. `code/.env.example` now names the Haiku ID.

**My reason:** cost, with about the same dev score, because code computes every number (D14). The model records question facts with quotes and writes the text. Code does the metrics, the limits and the money split, and the verifier checks the text.

- Dev score, 28 cases: Sonnet 5.5 got 28/28 and 27/28 decision exact. Haiku 5.5 got 27/28 in the gate run (`s11-haiku-samples37`) and 28/28 in three runs after the D16 fixes. Metric fields 212/212 on both models.
- Cost: Sonnet about $0.053 to $0.073 per case. Haiku $0.0034 per case on the full run `s11-haiku-full-500` (500 cases, $1.7214).
- Prices (USD per million tokens): input $0.10, output $0.50, cache reads $0.01, cache writes $0.125 (`llm.PRICES`; ours equals OpenRouter's cost on every call).
- The run command names the model (`OPENROUTER_MODEL=anthropic/claude-haiku-5.5 .venv/bin/python code/main.py --agent ...`), because `llm.load_env()` does not override a variable already set in the shell. That is how this session first ran on Sonnet. The ledger records all 2,356 calls of `s11-haiku-full-500` as `anthropic/claude-haiku-5.5`.

## D18. Ad records and unfunded deliveries as evidence; C3 tolerance; media paths as ad IDs (S12)

Decided in session S12 (round1), 2026-12-13, by me. I picked the class to fix first (Scorer A) and gave the cause; the agent checked it on case_17 and case_636 and proposed the fixes; I approved all four ("swap only when the owner ad is clear; otherwise R1 still fires"; "the delivery detail must give the spend and say why the row was not funded"). Left out on purpose: a keyword rule for case_09 and case_17 (tuning to the samples) and the R2a follow-up (frame times in seconds).

**What changed and why:**

1. **Ad records as evidence (Scorer A).** `evidence.ad_refs()` adds the ad record (its copy and CTA) for an ad whose own text the plan used: an ad with an accepted required_wording fact (`code_refs`, so the fallback row has it too) and the ad of each accepted creative recommendation (`agent.build_row`, after the model's refs). Why: `evidence.py` never cited an ad record, and Haiku rarely cites `ad_XX` itself; the samples cite the ad when the answer depends on its text (13 refs in 9 sample cases, dev and holdout). My guess (a required_wording fact) did not hold on dev: no dev case in this class had one in `s12-haiku-samples37`; the creative trigger covers 3 of 8 dev refs (case_636 ad_139, case_33 ad_85, case_34 ad_13).
2. **Every decision row's delivery (Scorer B).** `code_refs` now cites the delivery of every decision row, not only funded ones. An unfunded row's detail gives the spend and why it got nothing: the failed rule (`not_funded`, e.g. "secondary pending") or "no room: <stopped_by>" from a $0 booking step. Why: the code already cited those rows' outcome and secondary reports; the delivery is the spend side of the same cost. 4 of 5 dev misses (case_13, case_22 x2, case_23); case_15 delivery_249 is not a decision row.
3. **C3 within 50 ms (`verify.C3_TOLERANCE_MS`).** A timestamp's start and end must each be within 50 ms of a visible segment bound. Why: the model writes bounds to 0.1 s ("00:33.0" for 33011 ms); 14 of 15 C3 errors in `s12-haiku-full-500` were within 50 ms, and two of them (case_192, case_612) fell back and lost their creative recommendations. case_246 ("00:02.9" for 3000 ms) still fails.
4. **Media path to ad ID before the verifier (R1b).** `agent.resolve_media_paths()` runs on each submitted draft. In a creative recommendation, a path that is one of that recommendation's own ad's files becomes its `ad_variant_id`; in `evidence_refs`, a path becomes an ad ID only when exactly one of the case's ads owns it, or exactly one ad named by a creative recommendation owns it. Anything else is left, so R1 still fires. Why: paths are shared (213 ads, 80 paths; case_446's image belongs to 5 ads, case_639's to 4), so a plain lookup would guess. The trace keeps the model's own arguments; the verifier entry lists the swaps (`media_swaps`).

**Replay before coding** (saved drafts of `s12-haiku-full-500` through a scratch copy of the verifier; code not changed):
- Last drafts of the fallbacks: case_192 C3 → passes; case_612 C3 → passes; case_246 C3 → still C3; case_446 R1 → passes with the swap; case_639 C4+R1+R2 → C4+R2 (still a fallback: it quoted an address from the image).
- First drafts: case_71 and case_376 (C3) pass; 7 R1b cases pass (case_103, 132, 242, 257, 320, 581, 595).

**Checks:**
- Tests: 188 OK (12 new in `code/tests/test_d18.py`; `test_agent` now expects the unfunded delivery_01 with its reason). Mutation checks, each fails tests: tolerance 0 (1), swap off (3), ad refs off (3), not-funded reasons off (3).
- Dev 28, run `s12-d18-dev28`: decision exact 28/28, metric fields 212/212, comparisons 6/6, evidence recall 576/583 (was 570), 0 fallbacks, 1 retry, $0.1207.
- Full run `s12-d18-full-500` (Haiku 5.5): VALID; 7 fallbacks (expected about 2): R2a frame times 3 (case_71, case_246, case_435), S1 1 (case_275), K1 1 (case_63), C2 1 (case_109), C4 1 (case_409); none from C3 or R1b. 74 retries. First-draft C3 in WARN cases 9 → 2, R1 on a media path 15 → 3. Evaluator 419 PASS, 81 WARN (D6 2), 0 FAIL; hand checks 15/15. 2,103 calls (16 timeouts, all retried), $1.5346. Evidence refs 5,366 → 5,776 (313 ad records).
- Holdout 9, run `s12-d18-holdout9`, scored only after the code froze: decision exact 9/9, metric fields 58/58, comparisons 3/3, evidence recall 163/169 (unchanged; misses: 5 ad records, 1 delivery).
- case_50 leaves $51; case_36 gives ad_09 $125. 9 allocations differ from `s12-haiku-full-500`, all from different question facts the model recorded (7 required_wording, 2 min_outcomes), not from D18.
- Before and after on all 37 samples (no code change between the two D18 sample runs). Before: `s12-haiku-samples37` (pre-D18 code). After: `s12-d18-samples37b` ($0.1424, 0 fallbacks, 1 retry; holdout looked at a second time, nothing tuned on it). Evaluator verdicts come from `evaluate.review_case` on the sample requests; FAIL counts for the full runs are from `code/evaluation/main.py`.

  | Measure | Dev before | Dev after | Holdout before | Holdout after |
  |---|---|---|---|---|
  | Allocation exact | 28/28 | 28/28 | 9/9 | 9/9 |
  | Unallocated exact | 28/28 | 28/28 | 9/9 | 9/9 |
  | Primary status | 212/212 | 212/212 | 58/58 | 58/58 |
  | Secondary status | 212/212 | 212/212 | 58/58 | 58/58 |
  | meets_limit | 212/212 | 212/212 | 58/58 | 58/58 |
  | Evidence recall | 570/583 | 578/583 | 163/169 | 165/169 |

  Evaluator on the 37 samples: 34 PASS, 3 WARN, 0 FAIL before; 36 PASS, 1 WARN, 0 FAIL after. On the full run: 0 FAIL before (`s12-haiku-full-500`, 415 PASS, 85 WARN) and 0 FAIL after (`s12-d18-full-500`, 419 PASS, 81 WARN). D18 changes no allocation, unallocated amount or metric by design; it moves evidence recall and the WARN count. Holdout recall moved between the two D18 runs (163 and 165) with the same code: model variance in cited refs.

## D19. Indivisible ad-limit blocks; the fallback rationale names goal, limit and change (S12)

Decided in session S12 (round1), 2026-12-13, by me, after the Q1 requirements check. Yes to #1 and #4 in one rerun. No to #6 (the language check stays a prompt line; README known limit) and #7 (D13 stands). #5 (evaluator re-checks of creative claims and analyzed findings) only if time is left; not done.

**What changed and why:**

1. **Indivisible blocks (#1).** Q1 found 10 scored questions that say "Book at most one complete block at its signed amount. No partial blocks.", and the in-force ad limits say "Signed indivisible booking ... No partial placement". `allocate.book()` read every limit as a cap, so all 10 booked a partial block plus a second ad (case_54: ad_42 $71 + ad_41 $89), and the evaluator passed them. No sample case has this wording, so dev could not show it. Now (`allocate.py`):
   - An in-force ad limit whose reason says "indivisible" is all or nothing: exactly `max_spend_usd` when the budget and scope cap have room for all of it, else $0 ("does not fit the ... left").
   - When the question says "at most one complete block", only one such block is booked: the highest projected count (block ÷ historical spend × outcomes of that delivery, rounded down, `projected_count()`), ties by D3 (secondary rate, outcomes, ad ID). It must still pass the secondary check. The others are dropped with the reason; the plan carries `blocks` (each block, its projected count, `chosen`). Leftover money stays unallocated.
   - The rationale must match: verifier rule T5 requires a one-block rationale to name the booked ad and its amount.
   - Evaluator: a hard D4 check that an indivisible limit is funded exactly or not at all (`evaluate.review_case`), and case_54 as the 16th hand check.
2. **Fallback rationale (#4).** `agent.code_rationale(plan, request)` now opens with the client's goal and secondary limit ("Goal: the lowest cost per ..., with ... <= 12%."), says why money is left ("no ad passes", "no other passing ad has room", "the question allows one complete block, booked whole") and what would change the plan (a pending row by name, an ad that meets the limit, or a block that fits). Why: the 5 fallbacks of `s12-d18-full-500` named neither goal nor limit, and case_109 and case_275 left money without saying what would change the plan (D6 WARN).

**The 10 cases** (blocks: ad, $block, projected count; * = booked):

| Case | Blocks | Old (`s12-d18-full-500`) | New (`s12-d19-full-500`) |
|---|---|---|---|
| case_54 | ad_41 $150 (11) *; ad_42 $71 (7) | ad_42 $71, ad_41 $89; $0 left | ad_41 $150; $10 left |
| case_63 | ad_28 $131 (15) *; ad_29 $62 (9) | ad_29 $62, ad_28 $83; $0 left | ad_28 $131; $14 left |
| case_197 | ad_76 $142 (32) *; ad_75 $69 (20) | ad_75 $69, ad_76 $86; $0 left | ad_76 $142; $13 left |
| case_247 | ad_132 $107 (17) *; ad_131 $53 (12) | ad_131 $53, ad_132 $67; $0 left | ad_132 $107; $13 left |
| case_307 | ad_42 $151 (18) *; ad_41 $75 (13) | ad_41 $75, ad_42 $85; $0 left | ad_42 $151; $9 left |
| case_308 | ad_131 $112 (12) *; ad_132 $55 (8) | ad_132 $55, ad_131 $65; $0 left | ad_131 $112; $8 left |
| case_440 | ad_29 $138 (19) *; ad_28 $65 (12) | ad_28 $65, ad_29 $80; $0 left | ad_29 $138; $7 left |
| case_477 | ad_12 $116 (18) *; ad_13 $57 (12) | ad_13 $57, ad_12 $73; $0 left | ad_12 $116; $14 left |
| case_520 | ad_13 $123 (13) *; ad_12 $60 (8) | ad_12 $60, ad_13 $70; $0 left | ad_13 $123; $7 left |
| case_586 | ad_75 $139 (29) *; ad_76 $73 (19) | ad_76 $73, ad_75 $82; $0 left | ad_75 $139; $16 left |

Each block has one delivery, both blocks pass the secondary check, and no other ad passes in these cases; no other scored case has an indivisible limit or the phrase. Every new rationale names the booked block (T5 rejected no draft). case_54: "Fund ad_41 in California (scope_336) with the one signed $150 block, leaving $10 of the $160 budget unallocated. It projects 11 retained orders ..."

**Checks:**
- Tests: 198 OK (10 new in `code/tests/test_d19.py`). Mutation checks, each fails tests: indivisible off (7), one-block rule off (5), projected count 0 (5), T5 off (2), the change sentence off (1), goal text off (1), the evaluator's indivisible D4 off (1). Code-only plan: exactly the 10 block cases change allocation or metrics; VALID.
- Dev 28, run `s12-d19-dev28`: decision exact 28/28, metric fields 212/212, comparisons 6/6; evidence recall 575/583, one below the 576 baseline. D19 does not touch dev (no blocks, 0 fallbacks); the missed refs move between runs (D18 code: 576 and 578). I chose to go on and record it here. $0.1185.
- Full run `s12-d19-full-500`: VALID; 2,080 calls (0 failed), $1.5470; 7 fallbacks (case_41, 126, 184, 192, 379, 435, 490), 73 retries; evaluator 420 PASS, 80 WARN (all V1), 0 FAIL, D6 0; hand checks 16/16. The updated evaluator on the old `s12-d18-full-500` output: 10 FAIL, exactly the 10 block cases. All 7 fallback rationales state the goal and limit; case_490 ($41 left) says what would change the plan.
- 21 allocations differ from `s12-d18-full-500`: the 10 block cases, and 11 others from question facts the model recorded differently (required_wording in 10, min_outcomes in 2; case_61 both). case_50 still leaves $51; case_36 still gives ad_09 $125.
- Holdout 9, run `s12-d19-holdout9`, scored only after the code froze: decision exact 9/9, metric fields 58/58, comparisons 3/3, evidence recall 165/169. $0.0324.

## D20. Evaluator soft re-checks R3-R7; output.csv frozen (S12)

Decided in session S12 (round1), 2026-12-13, by me, after the requirements audit of `s12-d19-full-500` (Quality checks session). `output.csv` is frozen as run `s12-d19-full-500`: no logic change that touches the CSV and no more full runs. #6 (evaluator depth) is done in the evaluator only; #3, #4 and #5 stay as README known limits so the CSV stays the output of one run. Time limit 13:30 Dhaka; done at about 11:50.

**What changed and why:** the problem statement asks the evaluator whether creative claims follow from the evidence and whether a proposed test addresses cost and timing. The evaluator re-checked metrics, limits and IDs, but not those. Five soft checks were added to `evaluate.review_case()`. Each is a WARN, never a FAIL, and each uses the evaluator's own SQL (`evaluate.Raw`, now also returning visible segment reports, and `Raw.arms()` for a comparison's assigned deliveries):

1. **R3 quoted copy.** A copy line quoted in a creative recommendation (element copy, line, caption, sentence, CTA, button or body, word-bounded, so not "headline"; the reference not an image, frame or video description) must be in the copy or CTA of that ad, or of an ad the row cites (directly or through a delivery), since a line may be borrowed from a variant or peer.
2. **R4 window bounds.** Each end of a cited time window (`00:01.7-00:03.7`, `1.7 s to 3.7 s`) must be within 50 ms (as C3) of a segment bound of that ad, reported by as_of. Frame stills and clock times ("10:00 AM", "12:45 lock screen") are not window bounds and are not checked.
3. **R5 analyzed findings.** Each arm is recomputed from the raw ab_tests, delivery, outcome (success event) and secondary (secondary metric) rows, latest by as_of, pooled over its assigned deliveries. The finding must contain the outcomes or the cost per outcome, and the secondary rate or its counts, or say pending. Following N8, a finding may instead match the deliveries in the cohort scope (the scope of the comparison's first delivery): case_219 and case_52 rightly leave out a refill delivery recorded in another scope.
4. **R6 priced tests.** A proposed test is priced when a test_price fact was recorded, the question gives a price, or a visible ad-limit reason does ("costs $22 total", "$22 for each arm", "setup is $6 once"; a reason saying indivisible or "not a per-arm test fee" is a media block, not a test price). Then `estimated_cost_usd`, `available_for_test_usd` and `fits_budget` must be present. When the question gives a result date ("readout"/"result" ... "by"/"before" followed by a date), `fits_deadline` must be true or false. The R2 cost-field branch moved here; R2 keeps the decision rule and available = unallocated.
5. **R7 playback window.** When the question asks which portion played (playback window, portion, footage, played, viewers saw, segment) and the case has segment reports, the row must give a start-end window somewhere (creative, comparisons, evidence or rationale).

The first pass flagged 27 R3, 5 R4, 4 R5 and 4 R6 cases that were the checks' errors, not the agent's: image headlines and on-image text, borrowed lines from cited ads, frame stills and clock times, refill deliveries outside the cohort, and "test result before the demo preview" read as a date. Each rule was narrowed as above; every narrowing is in a test.

**Result on `s12-d19-full-500`** (output.csv unchanged, sha1 577efb3d; usage_report.md byte for byte the same; no model calls): 417 PASS, 83 WARN, 0 FAIL (was 420 / 80 / 0). R3 applied 97, flagged 1 (case_326: "Open on the scheduled post preview; Scheduling checklist" is in no ad's copy). R4 applied 19, flagged 0. R5 applied 96 arms, flagged 0. R6 applied 20, flagged 2 (case_433, case_459: prices in ad-limit_697/700, cost fields missing; case_433 `fits_deadline` null). R7 applied 12, flagged 3 (case_126, case_379, case_435, all code fallbacks, already WARN by V1). New WARN cases: case_326, case_433, case_459.

**Tests:** 5 new in `code/tests/test_review.py` (good row passes, broken row WARNs, no new FAIL, and the narrowed cases do not apply); 203 OK with `.venv/bin/python`. Mutation check: with each of R3-R7 disabled, its test fails. The test helper gives case_50's code-only proposed test the cost fields of its output.csv row, because the code-only row has no question facts and R6 now sees the price in ad-limit_10.

**Known limits (README):** #3 test prices from an ad-limit record (case_433, case_459), #4 fallback rows without the played window (case_126, case_379, case_435), #5 language comparisons without the audience's language setting (all 8: case_388, case_455, case_638-643; the audit named 4, a recheck found case_642/643 state es-US only in a scope evidence ref and case_638/639/641 not at all). R3 does not check image headlines; R5 does not check which arm a number is attributed to.
