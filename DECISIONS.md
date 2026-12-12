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
