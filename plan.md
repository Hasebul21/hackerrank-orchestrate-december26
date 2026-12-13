# plan.md v1 (2026-12-12T18:54:41Z, S03; gaps moved into B-steps 18:57Z)

Rules for this file: under 300 lines. Every fact names its file or record ID. Steps B1-B8 only. No code here.

## 0. The problem in my words (5 lines, written by me; the agent leaves this empty)
1. A marketing agency must decide where each client's remaining ad budget should go.
2. A good plan gets the best result on the client's main goal, without passing the second limit or the budget.
3. It uses only what was known by as_of, funds only eligible markets, and does not fund pending results unless the question gives a safe worst case.
4. The data has traps: for case_50, a newer $42 limit arrived after as_of, so the $47 limit still applies.
5. The model reads the question and the ads, the code calculates every number, and money without evidence stays unspent.

## 1. Contract checklist (input, output, format rules, deliverables)
- Input: dataset/marketing_requests.csv, 500 scored rows (case_36 to case_643). Samples: dataset/sample_marketing_requests.csv and dataset/sample_output.csv, 37 worked plans.
- Objectives in scored rows: cost_per_outcome 418, net_value 52, max_confirmed_outcomes 30. Operators: `<=` 490, `>=` 10.
- Output: output.csv at the repo root, written by the solution. Header: case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
- 500 rows in input order. UTF-8, LF. Compact JSON. [] means empty, null means not reportable, 0 means a measured zero.
- sum(allocation_usd) + unallocated_budget_usd == budget_usd (holds in all 37 samples, scratch/sample_patterns.md §4-5).
- Copy the sample shape: decision_metrics rows also carry `spend_usd` and `qualifying_outcomes` (36 of 37 samples); add `numerator`/`denominator` when the question asks for counts (case_636).
- Uploads: code.zip (the contents of code/), output.csv, chat_transcript.zip (log.txt and agent-trace.zip).
- code.zip holds README.md, requirements.txt, .env.example, prompts, evaluation/evaluation.md (one verdict per scored case), evaluation/usage_report.md and the scored agent traces.
- Never edit output.csv by hand. Fix the code and rerun.
- Runtime model: anthropic/claude-haiku-5.5 on OpenRouter (D17, replaces Sonnet 5.5 of D5). Model ID in OPENROUTER_MODEL and key in OPENROUTER_API_KEY, both in the git-ignored .env. Never in a tracked file or the log.
- Python 3.9: the project venv `.venv` is Python 3.9.6 (the system python3 is 3.14 and is not used). Every run and check, including the B1 syntax check, uses `.venv/bin/python`, so it tests the version we target. No `match`, no `X | Y` type hints, no 3.10+ stdlib calls.

## 2. Traps (ID | real record ID | defense | test)
Confirmed against the data in S03. "Scored n" = scored cases showing the pattern.

| ID | Real example | Defense (code, not model) | Test |
|---|---|---|---|
| T1 question claims | case_36: $22/unit ad_09, $25 ad_11, effective 2026-12-15 ≤ as_of; case_37: "deck credits one creative" is false | Values from the question enter only as question facts with a verbatim quote (§3). Deck/dashboard claims are never metrics (N3). | case_36 picks ad_09 (4819.36 vs 4259.36); case_37 picks ad_98 in Colorado |
| T2 as_of cutoff | case_50: ad-limit_11 ($42, 2026-01-28) after as_of 2026-01-27 | Every query goes through one `visible(as_of)` filter | case_50 uses ad-limit_10 $47 |
| T3 report dated on as_of | case_43: outcome-report_1643 (20, reported 2026-03-24 = as_of) | Cutoff is inclusive (`<=`), as the samples use: ab-test_32, secondary-report_581, ad-limit_01 | case_43 funds ad_41 $160 |
| T5a ineligible scope | case_38 scope_330 (eligible 0, ad_67 looks best) | Only `eligible = 1` scopes can be funded; others are evidence only | case_38 funds nothing in scope_330 |
| T5b scope cap | case_37 scope_656 Texas cap $35; case_62 scope_674 cap $20 | Allocation ≤ case_scopes.max_spend_usd | case_37 Texas gets $35 |
| T5c $0 ad limit | case_62 ad-limit_138 ($0, remaining_capacity 0) | Limit in force with 0 spend or 0 capacity blocks the ad; 17 scored | case_62: ad_136 $62, $63 unallocated |
| T6 settles after deadline | case_58 outcome-report_5213/5215 settle 2026-09-01 > deadline 2026-08-31 | Pending → status `pending`, never funded; the final count after as_of is ignored. Scored: primary 31, secondary 10 | case_58 funds ad_131 Texas $120 |
| T7 missing media or copy | ad_116 (no copy, no CTA); ad_58/ad_61 (media_path '') | Creative tool returns `null` fields; the verifier rejects any claim about a missing element | case_326 cites only copy lines |
| T8 same text, different scopes | case_37 vs case_526 (same question, flipped data) | No cache keyed by question; cache key = case_id. 342 scored share text | case_37 → ad_98, case_526 → ad_97 in Colorado |
| T9 `>=` limit | case_76: ad_21 83.33% fails, ad_23 88.18% passes (≥ 88) | meets_limit honors the operator; 10 scored, 4 samples (case_11, case_14, case_25, case_29) | case_76 funds ad_23 $135 |
| T11 peers and past reports | case_68 delivery_1977 (peer ad_95, peer scope, other event); case_46 delivery_1963 (own ad_58, ineligible scope, clicks only) | Benchmark only when event, audience and window match; else "idea only". 57 scored name a reference delivery | case_46: delivery_1963 not used as a benchmark; funds ad_58 scope_1082 $135 |
| T14 two changed elements | case_438 ab-test_438 (opening line + CTA); sample ab-test_32 (cups + flavor) | `varied` lists every changed element; no single-element credit when > 1 | case_32 finding says both changed |
| T15 test price and timing | case_88: ad-limit_13 terms, $22×2 + $6 = $50 > $17 left; result 2026-01-31 | Cost and date computed in code from limit or question terms | case_88 fits_budget false, fits_deadline true; case_50 fits_budget true ($51) |
| T16 incentive cost | case_59: inc 0.55, ad-limit_737 $9.20, ad-limit_739 $6.30 | Incentive formula (§6, to become D6) | case_59: ad_101 46.65 vs ad_102 26.00 → ad_101 $135 |
| T17 language | case_642 scope_1462 es-US + "Preferred language: Spanish"; ab-test_642 | Compare copy language and scope language both; never fund an ineligible scope | case_642 funds ad_191 $140; nothing in scope_1463 |
| T18 placement wording | case_326 (preview + checklist → ad_61) vs case_599 (calendar, no checklist → ad_58) | Model checks the wording; the verifier checks the quoted copy is in ads.ad_copy | case_326 → ad_61, case_599 → ad_58 |
| T19 budget base | case_01 ($180, brief says $580), case_34 ($0) | Base = request budget_usd; the brief's total and testing allowance are context only | case_34: [] and 0 |
| N1 effective vs reported | case_62 ad-limit_139 (reported 2026-10-07, effective 2026-10-11) | In force only if reported_on ≤ as_of AND effective_on ≤ as_of; latest effective_on wins. 68 scored | case_62 ignores ad-limit_139 |
| N2 latest report wins | case_43 (pending → final); case_76 outcome-report_1713, case_59 outcome-report_1669 after as_of | Per delivery and event, take the latest visible report. 84 scored have several; 22 a visible restatement | case_76 uses 288, not 128 |
| N3 decoy funnel rows | case_37 outcome-report_2773 (planning deck); case_58 outcome-report_1452 (dashboard rows) | Primary = stage `outcome` AND event = success_event only. 75 scored | case_37 |
| N4 secondary metric decoy | case_76 secondary-report_919 (rejected_eligible_area_claim_rate) | Filter on request secondary_metric. 10 scored | case_76 |
| N5 eligible scope, NULL cap | case_38 scope_329 | No scope cap; budget and ad limits bound. 73 scored | case_38 |
| N6 exactly at limit | case_38 82/1025 = 8% (≤ 8); case_642 worst case 2% | Integer compare `num×100 <= limit×den`; inclusive. 23 scored | case_38 ad_67 passes |
| N7 round down projections | case_59 135×220/1024.2 = 28.998 → 28 | floor, never round | case_59 |
| N8 one ad, several deliveries | case_58 delivery_698 + delivery_699 (ad_184) | Pool spend and outcomes; list both IDs. 10 scored | case_58 comparison lists both |
| N9 terms in limit reason | ad-limit_10, ad-limit_13 (test terms), ad-limit_737 (contribution) | Tool returns `reason` text; the model extracts terms with a quote; code verifies. 30 scored | case_50, case_59, case_88 |
| N10 third objective | case_03 (only sample), 30 scored | Primary = qualifying outcome count, most wins among passing (case_03: ad_06 15 in scope_76) | case_03 exact match |
| N11 question overrides a pending record | case_642: 0/98 + 2 unresolved vs secondary-report_2494 pending | Bounds from the question → best/worst case; decision on worst case | case_642 secondary 2, status `projected`, meets_limit true |
| N12 same region, ineligible | case_58 scope_243 (Texas reserve), case_46 scope_1081 | Eligibility per scope_id, never per region | case_58 |
| N13 several media files | ad_33, ad_36, ad_103, ad_104, ad_106, ad_153 (paths split by newline) | Split media_path on `\n` | creative tool lists all files |

Not found in the data (S03 sweep of 500 scored cases, zero hits; one small guard each, no features): deliveries after as_of, peer ads in client scopes, ads from another campaign, decoy outcome-stage events, zero denominators, several secondary windows, A/B tests or video segments after as_of. remaining_capacity > 0 occurs only in sample ad-limit_01 (12, not binding), so scored data needs only "0 blocks".

## 3. Architecture (where the runtime model is used and why)
```
request row ─► agent.py (runtime model, tool loop) ──draft JSON──► verify.py ──ok──► writer.py ─► output.csv
                 │ calls tools.py                                   │ reject (1 retry with errors)
                 ▼                                                  ▼ still bad
   data.py (visible(as_of), latest) ◄── metrics.py, allocate.py,    fallback: code-only plan from
   comparisons.py compute every number                             metrics + allocate + comparisons
evaluate.py ─► evaluation/evaluation.md      ledger in agent.py ─► evaluation/usage_report.md
```
- The model is the agent. It reads the brief and question, decides which tools to call, reads creatives, and drafts the creative ideas, proposed tests, rationale and evidence notes. It also returns question facts: per-unit values, required wording, test prices, counts given only in the text. Each fact carries a verbatim quote.
- Code owns every number: metrics, statuses, meets_limit, eligibility, caps, limits, the allocation, unallocated budget, test cost and dates. The model may restate a number but cannot set one.
- Why the model is needed: questions vary in wording (342 share text, but 158 do not), and some rules live only in prose: required wording (case_326), question-given values (case_36), worst-case bounds (case_642), terms in limit reasons (N9). Creative claims need someone to read copy and media.
- Verifier rules: every number in the draft must equal a computed value or a question fact whose quote is verbatim in the question or in an in-force limit's reason (the same rule as compute_plan). Every source_id must exist and be visible at as_of. Every funded scope must be eligible. Allocations must equal the code's allocation from the last compute_plan call. Schema per dataset/output_json.md.
- Tools (JSON schema, read-only): get_brief(campaign_id), get_scopes(case_id), get_performance(case_id) → computed metric rows, get_limits(case_id) → in-force limits with reason text, get_ab_tests(case_id), get_creative(ad_id, frames) → copy, CTA, media list, video segments, and image input (D2, below), record_question_fact(kind, value, quote).
- compute_plan(question_facts) → the code's allocation, unallocated budget, metric rows (with requested bounds, B4) and test cost and fits fields. The model calls it after recording its question facts and copies its numbers into the draft; this is how it sees what the verifier will demand. Facts it takes: minimum outcome count, required wording (ad IDs that pass), per-unit value with effective date, secondary bounds, test prices and dates. Only facts whose quote is verbatim in the question (or in an in-force limit's reason) are applied.
- Images (D2): ad images and video frames go to the model as image input (base64 content parts in the OpenRouter request), only through get_creative and only when the question turns on a creative detail. Video frames are cut with imageio-ffmpeg at the segment boundaries in video_segment_metrics (e.g. delivery_520: 0, 3, 4, 7.8 s); a video with no segment rows gets 0 s and its midpoint. Frames are cached in `.cache/frames/` at the repo root (already git-ignored, outside code.zip) by ad_id and time.
- Cost control: one model call loop per case, tool results compact, prompt cached as a static system prompt. Target ≤ 6 calls per case.

## 4. Build steps B1-B8
Modules (code/), about 2,650 lines of Python 3.9 in total: data.py 250, tools.py 360, metrics.py 320, allocate.py 270, comparisons.py 250, agent.py 330, verify.py 250, writer.py 120, evaluate.py 330, main.py 170. Plus prompts/agent_system.md, README.md, requirements.txt.

**B1 skeleton (60 min).** Goal: main.py runs end to end on one case with stub outputs. Files: main.py, data.py, writer.py, requirements.txt, README.md.
- main.py takes `--dataset` and `--out`. Defaults come from main.py's own location, not the current folder: `<main.py dir>/../dataset` and `<main.py dir>/../output.csv` (repo root). code.zip leaves out dataset/ (SUBMISSION.md), so from an extracted code.zip the README command passes `--dataset`.
- code/README.md starts with the SUBMISSION.md sections: setup, one command to reproduce output.csv, how comparison results are used, how the evaluator reviews decisions, model cost and nondeterminism (placeholders filled in B8), plus the existing "its API" note.
- data.py: read-only SQLite (`mode=ro`), `visible(as_of)` with `<=` on reported_on (and effective_on for limits), latest-report helper, media_path split.
- code/requirements.txt pins `imageio-ffmpeg==0.6.0` (D2; bundles ffmpeg 7.1, checked in .venv), so a clean clone gets the same version. HTTP to OpenRouter uses the stdlib (urllib), so this is the only dependency and nothing needs a system install.
- Local state goes in `.cache/` at the repo root (already in .gitignore, outside code.zip): `.cache/runs/<run_id>/` for saved cases, `.cache/frames/` for frames. B1 adds `/code/traces/` to .gitignore; the traces still ship in code.zip because packaging copies files from disk into `submission-stage/` (SUBMISSION.md), not from git.
- code/README.md setup works without pip in .venv: `uv venv --python 3.9 .venv`, then `uv pip install --python .venv/bin/python -r code/requirements.txt`. Without uv: `python3.9 -m venv .venv` (this venv includes pip), then `.venv/bin/python -m pip install -r code/requirements.txt`.
- Traps: T2, T3, N1, N2, N13, Python 3.9 syntax.
- Done when: `.venv/bin/python code/main.py --cases case_01` from the repo root and `../.venv/bin/python main.py --cases case_01` from code/ both read dataset/ and write the same one-row output.csv at the repo root, with the exact header; `--dataset /tmp/x` fails with a clear "dataset not found" message; README.md has all five SUBMISSION.md section headings; `.venv/bin/python -m py_compile code/*.py` passes, every module imports under `.venv/bin/python` (an `X | None` hint compiles on 3.9 but fails at import), and a grep finds no `match ` or `| None`; header matches dataset/output.csv byte for byte; in a fresh `uv venv --python 3.9` the README's uv step installs imageio-ffmpeg 0.6.0 and the ffmpeg from `imageio_ffmpeg.get_ffmpeg_exe()` prints version 7.1.

**B2 scorer (45 min).** Goal: evaluate.py scores any output CSV against sample_output.csv by case_id, before logic exists. Files: evaluate.py.
- Metrics: allocation exact match, unallocated exact match, allocation precision/recall over (ad, scope), primary/secondary status, meets_limit, comparison IDs and status, evidence-ref recall. Dev and holdout printed apart.
- Done when: scoring sample_output.csv against itself gives 100% on all metrics; scoring the stub gives the expected low baseline; the split (§5) is a constant in one place.

**B3 tools (100 min).** Goal: every tool returns as_of-filtered, case-scoped records. Files: tools.py, data.py.
- get_performance follows each delivery from the first interaction to the qualifying outcome (problem_statement.md): impressions, clicks, interactions, video starts, then the funnel-stage events, then the success event. Funnel rows carry `stage: funnel` and never feed the primary metric (N3).
- get_creative cuts video frames at segment boundaries with imageio-ffmpeg (D2) and returns image files as image input parts; static ad images are returned the same way. compute_plan is a thin wrapper here; its logic lands in B4-B6.
- Traps: T5a (eligible flag in scope rows), T7 (null copy/CTA/media), T11 (peer and reference deliveries labelled with ad_source, scope case_id, event), N3 (funnel rows labelled), N4, N9 (limit reason text returned whole), N12, N13.
- Done when: for case_01, case_12, case_13 the tool outputs list exactly the record IDs in DECISIONS.md D1 and INTERVIEW_NOTES.md; secondary-report_05 (2026-06-08) never appears for case_01; case_50 limits show ad-limit_10 only as in force; get_creative("ad_13") for case_34 returns 4 frames at 0, 3, 4 and 7.8 s (video-segment_443/444/473/474), and ad_58 returns copy with no image; get_performance for case_58 delivery_698 lists draft_created 355 and dashboard_rows 25 as funnel and outcome-report_5213 as the pending outcome; for case_37 outcome-report_2773 (planning deck) is labelled funnel.

**B4 metrics (60 min).** Goal: decision_metrics rows for all three objectives. Files: metrics.py.
- cost_per_outcome = spend / outcomes; net_value per D1 and the §6 incentive formula; max_confirmed_outcomes = outcome count. Secondary = latest visible report for the request metric; pending → value null, meets_limit null; integer compare; operator honored.
- Requested bounds: when the question asks for them (case_642, case_643), the secondary object gets extra fields, as dataset/output_json.md allows ("uncertainty bounds ... when the request calls for them"): `best_case`, `worst_case` (percent), `max_additional_failures` (count still within the limit), with status `projected` (D4). Samples that ask for a tolerance (case_03, case_08, case_28) keep the standard keys and state it in the rationale, so the rationale states it too.
- Traps: T6, T9, T16, N2, N5-N8, N10, N11.
- Done when: decision_metrics match the samples on value, status and meets_limit for all dev cases; case_12 reproduces all 8 rows in D1; case_03 reproduces its rows; case_59 gives 46.65 and 26.00; case_642 ad_191 gives best 0, worst 2, max_additional_failures 2, meets_limit true; case_643 ad_191 gives best 1, worst 3, max_additional_failures 1, meets_limit false.

**B5 allocation (90 min).** Goal: allocations and unallocated budget equal the samples. Files: allocate.py.
- allocate.py takes the question facts from compute_plan: minimum outcome count (case_43 "at least 9"; 40 scored cases use this phrase, none drops an ad at the S03 check, so it is a guard), required wording (case_326, case_599), per-unit value (case_36), secondary bounds (case_642, case_643).
- Rank and fill (D12, S08; replaces "one winner per scope"): every passing (ad, scope) pair (meets_limit true, question filters applied) is ranked by efficiency: lowest cost per outcome, highest net value per dollar (D1 step 2), most outcomes per dollar. Fill in that order; room = min(scope cap left, ad limit in force, budget left). When the best ad hits its ad limit, the next passing ad fills the rest of that scope (case_26: ad_117 Florida $50 after ad_120 stops at $25). Tie rule per D3. Pending ads are never funded (D4). Full-budget reservation cases (N9, §6 incentive formula): at most one, only if net value > 0.
- Traps: T2, T5a-c, T19, N1, N5, N12.
- Done when: allocation and unallocated exact match on ≥ 26 of 28 dev cases (no sample needs a question fact for its allocation); case_01 = 55/110/15, case_12 = 75/50/0, case_13 = []/200, case_26 = 25/87/50/0; sum rule holds in every row. With hand-written facts on scored cases: case_326 → ad_61 $135 and case_599 → ad_58 $135 (wording); case_36 → ad_09 $125 (per-unit value); case_642 → ad_191 $140 and case_643 → no money to ad_191 (worst case 3% > 2%); case_43 → ad_41 $160 with "at least 9" applied and nothing changed.

**B6 comparisons (75 min).** Goal: analyzed and proposed comparisons. Files: comparisons.py.
- Analyzed only when an ab_tests comparison on the case's deliveries is visible at as_of. Arms with several deliveries are pooled (N8). `varied` lists every changed element (T14).
- Analyzed `finding` (output_json.md, problem_statement.md): each arm's primary and secondary result, which arms met the limit, which are pending, spend and qualifying outcomes (or the counts behind a rate), what changed, how both metrics moved, and whether it changes today's plan. Code supplies the numbers; the model writes the sentence.
- Proposed `decision_rule`: the primary result and the secondary limit that would make the client switch, both named (e.g. "Switch if cost per fulfilled order falls and uninstalls stay at or below 10% after both arms settle", case_01).
- Proposed only when the question asks for a test. Cost = arms + one-time fees from the question or limit reason; available = budget − rollout; fits_budget; fits_deadline only when a result date is given (start = day 0, + ceil(n/per-day) delivery days + review days).
- Traps: T14, T15, T17, N8, N9.
- Done when: case_01, case_32, case_636, case_637 comparisons match the samples on status, arms, IDs and the fits fields; case_88 gives fits_budget false and fits_deadline true; case_50 gives fits_budget true and fits_deadline true (start 2026-01-28, 1 delivery day, 2 review days, result 2026-01-31); the case_01 and case_32 findings contain both arms' primary and secondary values and meets_limit status (case_32: 18 at $2 and 2%, 12 at $3 and 3%); every proposed comparison in dev and holdout has a decision_rule naming the primary metric and the secondary limit.

**B7 model agent (90 min).** Goal: the runtime model drafts the plan with tools; the verifier gates it. Files: agent.py, verify.py, prompts/agent_system.md.
- New creative brief when the question asks for a new ad (case_188 "new still", case_275 "brief for one new still-image ad"): `ad_variant_id: null`, the image or video scene, headline or copy, CTA, and the creative details and results that led to it, each cited in evidence_refs_json. Peer-idea requests (19 scored, e.g. case_68 "Suggest one idea from the peer creative") cite the peer detail and use the client ad it would edit, or `null` only when there is no base variant.
- Rationale: one short sentence on what would change the plan whenever money stays unallocated or a pending result is involved (problem_statement.md: "explain what would change the plan"). Samples keep rationales to 2-3 sentences (1 of 37 states this outright, e.g. case_04), so this is one clause, not a paragraph.
- OpenRouter chat completions with tool calls and image input (D2); model from OPENROUTER_MODEL; timeouts; one retry with the verifier's errors; then code fallback. Token ledger per call.
- Agent trace per case: code/traces/<case_id>.json with the messages, tool calls, tool results (images as file paths, not bytes), verifier results, tokens and fallback flag. Never the request headers or the key; before saving, the trace is scanned for the key's value and for `sk-or-`, and a hit stops the run. (code/traces/, not the repo's agent-trace/, which holds the coding-session traces.)
- Traps: T1, T7, T8 (cache by case_id), T11, T17, T18, N11.
- Done when: on 5 dev cases (case_01, case_03, case_12, case_13, case_34) the verifier passes on the first or second try; every verifier rejection names the rule; scores do not drop below the code-only run; each of the 5 has a trace file; case_34's trace shows frames sent as image input; no key in any log or trace; case_275 returns one creative recommendation with a null ad_variant_id and scene, copy and CTA, each citing a source_id the verifier accepts; case_68 cites a delivery_1977 / ad_95 detail; the verifier rejects a draft whose rationale leaves money unallocated without saying what would change the plan.

**B8 evaluator and full run (105 min build, plus the run).** Goal: final output.csv, evaluation.md, usage_report.md, 500 traces, finished README. Files: evaluate.py, main.py, README.md.
- evaluation.md: one verdict per scored case_id with its reason and the relevant steps (SUBMISSION.md): which evidence was retrieved (record IDs), which metrics and comparisons were checked, whether eligibility, budget and the secondary limit held, and the verifier's retries or fallback.
- CSV checks (SUBMISSION.md), run by evaluate.py on the written file: header equals the contract exactly; parsed record count is 500 and every case_id matches marketing_requests.csv; every `_json` cell parses to an array of objects; JSON is compact and single-line; UTF-8 and LF; pending counts are `null`, measured zeros `0`.
- README finished: the one reproduce command (`.venv/bin/python code/main.py --workers 8`), how comparison results are used (B6), how the evaluator reviews decisions (this step), measured cost per request and total from usage_report.md, and nondeterminism (model text varies; computed fields do not, per the clean-clone check).
- Parallel workers (thread pool, `--workers`, default 8) with backoff on HTTP 429 and 5xx. Each finished case is saved at once to `.cache/runs/<run_id>/<case_id>.json`; a rerun skips saved cases, so a crashed run resumes. output.csv is written from the saved cases in input order.
- Measure first: run the 5 B7 dev cases with workers and record wall time, calls, input and output tokens and cost; extrapolate to 500 before starting the full run.
- Estimate to check against that measurement: about 6 calls, 45k input and 3k output tokens per case → $0.09 + $0.03 ≈ $0.12 per case, about $60 for 500 at $2 / $10 per million (D5); about 60 s per case, so 500 cases on 8 workers ≈ 65 min. Image cases cost more; prompt caching costs less. If the measured cost is over 2× this, stop and ask me before the full run.
- Holdout scored once, after dev is frozen. Scored cases get one verdict each (evidence, reasoning, decision) from the deterministic checks plus the verifier log.
- Clean-clone check, on the 37 sample cases only (not all 500, to save cost and time): a fresh clone set up only with the code/README.md steps, run with `.venv/bin/python` and an empty `.cache/`; it compares allocations, unallocated budget, decision metrics (value, status, meets_limit) and comparison IDs and fits fields with the main checkout's run of the same 37 cases. Rationale, creative text and findings may differ because the model writes them. code/README.md states this.
- Done when: 500 rows in input order; every case_id once; every JSON cell parses; sum rule holds; all CSV checks above pass on the final output.csv; evaluation.md has 500 verdicts, each with a reason and at least one record ID or step; README has no placeholder left and its command reproduces the 37-sample computed fields in the clean clone; usage_report.md, from the final full run that wrote output.csv, lists the provider (OpenRouter) and model name, number of model calls, input and output tokens, total tokens, average tokens per request, estimated total cost and estimated cost per request (per-request figures divided by the number of requests in the run), with a per-model breakdown and overall totals if more than one model is used; code/traces/ holds 500 trace files with no key in any, and the staged code.zip contains them; the clean-clone check passes on the computed fields of the 37 sample cases.

## 5. Evaluation (dev/holdout split, metrics, 3+ custom cases)
- Dev (28): case_01, case_02, case_03, case_04, case_05, case_06, case_07, case_09, case_10, case_11, case_12, case_13, case_15, case_17, case_18, case_19, case_20, case_22, case_23, case_24, case_25, case_26, case_28, case_30, case_31, case_33, case_34, case_636.
- Holdout (9): case_08, case_14, case_16, case_21, case_27, case_29, case_32, case_35, case_637. case_16's sample allocation was seen in S08 (DECISIONS.md D12); no holdout case is opened again before the B8 score.
- Spread: net_value 1 dev (case_12) / 1 holdout (case_27); max_confirmed_outcomes only sample case_03 in dev; `>=` 2 dev (case_11, case_25) / 2 holdout (case_14, case_29); analyzed comparison 1/1 (case_01 / case_32); proposed with prices 1/1 (case_636 / case_637); $0 ad limits in holdout (case_35 ad-limit_07); limit dated on as_of in holdout (case_16 ad-limit_05).
- Metrics: see B2. Test results printed apart from accuracy.
- Custom checks on scored cases (expected values from the S03 hand trace):
  - case_50: ad_01 New York City $47 (ad-limit_10), ad_05 Chicago $68, $51 left; test $50 fits_budget true.
  - case_88: ad_01 $81 (ad-limit_13), ad_05 $68, $17 left; test $50 fits_budget false, fits_deadline true.
  - case_43: ad_41 $160 (outcome-report_1643 visible on as_of).
  - case_62: ad_136 $62 (ad-limit_140); ad_135 blocked by ad-limit_138; ad-limit_139 not in force.
  - case_59: ad_101 $135, net 46.65; ad_102 26.00.
  - case_642: ad_191 $140; worst case 2% meets ≤ 2; nothing in scope_1463.
  - case_643: same text pattern with 1 misroute adjudicated; worst case 3% > 2%, so ad_191 gets nothing.
  - case_76: ad_23 $135; ad_21 fails at 83.33%.
  - case_37 / case_526: ad_98 vs ad_97 in Colorado.

## 6. Decisions log pointer (DECISIONS.md)
- My decisions, in my words: tie rule, pending rule, ad-limit date rule, cap order, net_value formula, when to propose a test, video frame tool, runtime model.
- D1 net_value (done, S02): qualifying_outcomes × outcome_value_usd − spend_usd; checked on case_12 and case_27.
- D2 video frame tool = imageio-ffmpeg, frames at segment boundaries (S03). D3 tie rule = lower secondary rate, then more outcomes, then lower ad_id (S03). D4 pending rule = never fund, report pending/null; decide on the worst case when the question gives a bound (S03). D5 runtime model = anthropic/claude-sonnet-5.5 on OpenRouter, $2 / $10 per million input / output tokens; replaced by D17 = anthropic/claude-haiku-5.5, $0.10 / $0.50 (S11).
- D1 open question, resolved here from the data (to copy into DECISIONS.md as D6 in my words):
  - **incentive_cost_usd (10 scored rows: case_59, case_145, case_245, case_282, case_291, case_343, case_346, case_470, case_518, case_626).** Each question states the same rule word for word: "project whole qualifying outcomes by multiplying its reservation price by historical outcomes per historical ad dollar and rounding down. Use the signed contribution per qualifying order before incentives, subtract the per-order incentive in this request, then subtract the reservation price from total contribution." So net = floor(P × n / spend) × (c − incentive) − P, where P = reservation price (the ad limit's max_spend_usd, equal to budget_usd in all 10), c = signed contribution from the in-force ad limit's reason (e.g. ad-limit_737 $9.20), n and spend from the ad's own delivery. At most one reservation; unallocated if no net value > 0. Secondary must be settled ("settled historical secondary rate"). Each of the 10 has exactly two in-force signed limits (S03 query).
  - **No outcome_value_usd and no incentive (6 rows: case_36, case_44, case_158, case_296, case_532, case_569).** The per-unit value is in the question ("signed contribution per qualifying unit", effective date given). D1's formula applies with that value; the model extracts it as a question fact with its quote and effective date, which must be ≤ as_of.
- Still to write in my words: ad-limit date rule = N1; cap order = min(scope cap, limit, budget left); when to propose a test (only when the question asks, scratch/sample_patterns.md §8).

## 7. Freeze rules (time, what may still change)
- Feature freeze: Sun 13 Dec 15:00 Dhaka (09:00 UTC). Plan updated 18:57 UTC on 12 Dec, leaving 14 h 3 min. B1-B8 sum to 10 h 25 min (60+45+100+60+90+75+90+105 min), plus about 65 min for the full run: 11 h 30 min, leaving about 2 h 30 min of slack with no breaks.
- After it: no logic changes. Only the final run (it refreshes both reports), the clean-clone check, hand checks and packaging.
- Packaging checklist (SUBMISSION.md, agent_trace_instructions.md):
  1. Move any earlier code.zip aside. Stage code/ into a clean `submission-stage/`: no .venv, .cache, dataset/, .env, `__pycache__`, editor files, .git or nested zips; code/traces/ (500) and both reports included.
  2. Scan the staged files for the API key value, `sk-or-` and `.env`; any hit stops packaging.
  3. From `submission-stage/`: `zip -r ../code.zip .`; list it; extract to a clean folder; check README, main.py and requirements.txt are present; run the README command with `--dataset` pointing at the kickoff dataset and confirm it starts.
  4. Coding-session traces: after this session and the build sessions close, confirm agent-trace/claude-code/ holds every session (the hooks copy them). Redact private work domains from the staged traces and record each redaction, missing export or incomplete history in log.txt. This step is mine, by hand: CLAUDE.md bars the coding agent from writing log.txt or agent-trace/.
  5. Zip agent-trace/ into agent-trace.zip; `python3 -m zipfile -c chat_transcript.zip log.txt agent-trace.zip`; `python3 -m zipfile -l chat_transcript.zip` shows both at the root and both open.
  6. code.zip, output.csv and chat_transcript.zip sit at the repo root and stay out of git (.gitignore).
- A late idea goes in evaluation.md under "Next improvements". Do not build it.

## 8. Open questions
- Answered in S03 (move to DECISIONS.md in my words):
  - Report dated exactly on as_of: available (T3; samples use ab-test_32, secondary-report_581, ad-limit_01).
  - Ad limits: both reported_on and effective_on must be ≤ as_of (N1; case_62 ad-limit_139).
  - remaining_capacity: only 0 matters in scored data (17 limits, all with $0 spend); ad-limit_01's 12 is a sample and not binding.
  - Extra JSON keys: copy the sample's shape (§1).
  - incentive_cost_usd: resolved, §6.
  - Video tool (D2), tie rule (D3), pending rule (D4), runtime model (D5).
  - case_642 worst case 2%: status `projected`, meets_limit true (D4), because the result has not settled by the cutoff.
  - "Running the solution through its API" (AGENTS.md step 3, SUBMISSION.md): read as the OpenRouter API for the runtime model. An interpretation; neither AGENTS.md nor problem_statement.md defines it. Stated in code/README.md.
- §0 lines 8-10: my reasons are in DECISIONS.md ("plan.md §0: why I kept these lines").
- v1 rules-check gaps (problem_statement.md, AGENTS.md, SUBMISSION.md), moved into the steps: dataset and output paths → B1; README → B1 and B8; evaluation.md reasons and steps → B8; decision_rule and finding → B6; new creative brief and "what would change the plan" → B7; CSV checks → B8; packaging → §7; funnel counts → B3.
- Still open: none.
