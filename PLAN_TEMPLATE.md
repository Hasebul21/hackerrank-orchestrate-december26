# plan.md (draft; P8 marks it v1 with the UTC time)

Rules for this file: under 300 lines. Every fact names its file or record ID. Steps B1-B8 only. No code here.

## 0. The problem in my words (5 lines, written by me; the agent leaves this empty)

## 1. Contract checklist (input, output, format rules, deliverables)
- Input: dataset/marketing_requests.csv, 500 scored rows (case_36 to case_643). Samples: dataset/sample_marketing_requests.csv and dataset/sample_output.csv, 37 worked plans.
- Output: output.csv at the repo root, written by the solution. Header: case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
- 500 rows in input order. UTF-8, LF. Compact JSON. [] means empty, null means not reportable, 0 means a measured zero.
- Uploads: code.zip (the contents of code/), output.csv, chat_transcript.zip (log.txt and agent-trace.zip).
- code.zip holds README.md, requirements.txt, .env.example, prompts, evaluation/evaluation.md (one verdict per scored case), evaluation/usage_report.md and the scored agent traces.
- Never edit output.csv by hand. Fix the code and rerun.
- Runtime model: anthropic/claude-sonnet-5.5 on OpenRouter. Model ID in OPENROUTER_MODEL and key in OPENROUTER_API_KEY, both in the git-ignored .env. Never in a tracked file or the log.

## 2. Traps (ID, real example, how we handle it, which test proves it)
- One line per trap, T1-T19 as confirmed in P6, plus any new ones: ID | real record ID | defense | test.
- Not found in the data (one small guard each, no features): deliveries after as_of, peer ads in client scopes, ads from another campaign, decoy outcome events, zero denominators, several secondary windows, A/B tests or video segments after as_of.

## 3. Architecture (one diagram in text; where the runtime model is used and why)
- The runtime model is the agent. It reads the brief and the question, calls our tools, and drafts the plan, creative ideas, proposed tests and rationale.
- Code computes every number, applies as_of, caps and limits, and verifies the draft. One retry, then the code fallback.
- Flow: request row -> tools -> model draft -> verifier -> writer -> output.csv. Evaluator -> evaluation.md. Ledger -> usage_report.md.

## 4. Build steps B1-B8
For each: goal, files, traps covered, done-when check, time box.
- Time boxes: B1 skeleton 45 min, B2 scorer 45, B3 tools 75, B4 metrics 60, B5 allocation 90, B6 comparisons 60, B7 model agent 60, B8 evaluator and full run 45.

## 5. Evaluation (dev/holdout split, metrics, 3+ custom cases)
- Split the 37 samples: about 28 dev and 9 holdout, spread across objectives and >= limits. case_01, case_03, case_12 and case_13 in dev. case_27 in holdout.
- Score by case_id: allocation exact-match, unallocated exact-match, allocation precision and recall (ad x scope), metric status, meets_limit, comparison IDs and status, evidence-ref recall. Print test results apart from accuracy.
- Custom checks on scored cases: case_50 uses the $47 limit (ad-limit_10); case_43 follows my tie rule; case_642 funds nothing in the ineligible scope_1463.

## 6. Decisions log pointer (DECISIONS.md)
- My decisions, in my words: tie rule, pending rule, ad-limit date rule, cap order, net_value formula, when to propose a test, video frame tool, runtime model.

## 7. Freeze rules (time, what may still change)
- Feature freeze: Sun 13 Dec 15:00 Dhaka (09:00 UTC).
- After it: no logic changes. Only the final run (it refreshes both reports), the clean-clone check, hand checks and packaging.
- A late idea goes in evaluation.md under "Next improvements". Do not build it.

## 8. Open questions
- remaining_capacity in case_scopes.sqlite: the cap left after past spend, or the full cap?
- Ad limits: does effective_on or reported_on meet the cutoff?
- Is a report dated exactly on as_of available (case_43)?
- Sample outputs use keys beyond output_json.md: copy the sample's shape?
- The net_value formula: check it against case_12 and case_27.
- AGENTS.md says "running the solution through its API": what does it mean?
- Video frames with no ffmpeg on this Mac: which tool?
- When S01-S02 already answered one, write the answer with its record ID and move it to DECISIONS.md.
