# Status

Updated 2026-12-13, session S06 (b3-tools). Not committed yet.

## Where we are

B3 (tools) is done. `code/tools.py` gives the runtime model read-only, as_of-filtered tools bound to one case. Decisions D9 (report snapshot rule) and D10 (ad-limit date rule) recorded. Next: B4, metrics (metrics.py).

| Session | Step | State |
|---|---|---|
| S01 | understand the problem | done, committed |
| S02 | explore the data | done, committed |
| S03 | plan v1, decisions D1-D5 | done, committed |
| S04 | B1 skeleton, decision D7 | done, committed (1feb633) |
| S05 | B2 scorer, decision D8 | done, committed (0259e42) |
| S06 | B3 tools, decisions D9, D10 | done, awaiting review and commit |
| next | B4 metrics | not started |

## What exists in code/

- `main.py`: entry point. `--dataset`, `--out`, `--cases`, `--check`. Default paths come from main.py's own folder.
- `data.py`: read-only SQLite; `visible(as_of)` (inclusive `<=`, limits also need `effective_on <= as_of`), `latest_report()`, `split_media_path()`. New in S06: `scopes_by_ids`, `deliveries_by_ids`, `peer_deliveries(campaign_id)`, `reports_for(table, delivery_ids)`, all through `visible()`.
- `tools.py` (new, S06): `Tools(ds, request)` with `get_brief`, `get_scopes`, `get_performance`, `get_limits`, `get_ab_tests`, `get_creative(ad_id, images)`, `record_question_fact`, `compute_plan` (stub until B4-B6), `call(name, args)` dispatcher, `TOOL_SCHEMAS`, `image_part(path)` for OpenRouter image input, frame cutting with imageio-ffmpeg into `.cache/frames/`.
- `writer.py`, `validate.py`, `llm.py`, `evaluate.py`: unchanged.
- `tests/`: 63 tests (17 new in `test_tools.py`).
- Run one tool by hand: `.venv/bin/python code/tools.py <case_id> <tool> [--ad ad_X] [--images]` (prints JSON).

## Interview trace

`Tools.get_performance()` on case_58 delivery_698: impressions 21310 → clicks 890 → interactions 1088 → draft_created 355 (funnel) → dashboard_rows 25 (funnel, "never primary") → outcome-report_5213 `pending`, count null. outcome-report_5214 (17, reported 2026-09-01) is after as_of 2026-08-28 and never appears.

## Last verified (S06)

- `.venv/bin/python -m unittest discover -s code/tests -t code`: 63 tests OK (Python 3.9.6). `py_compile` passes; no `match`/`| None`. `main.py --check`: all checks passed.
- Coverage: all 843 record IDs cited in the 37 sample outputs are reachable through the tools (0 missing).
- Leak sweep: 537 requests (500 scored + 37 samples), 0 records dated after as_of in any tool output. Also a unittest.
- Mutation checks: a strict cutoff (`<`) fails the case_43 test; counting funnel rows as primary fails the case_58 and case_37 tests.
- ad_13 frames at 0, 3, 4, 7.8 s (video-segment_443/444/473/474); the 4 s frame shows the order-ahead phone shot.

## Scores

Unchanged from S05 (B3 adds no plan logic): dev decision exact 2/28 (7.1%), holdout 0/9 (stub).

Output impact checked: `main.py` on the 37 sample cases writes `scratch/b3_samples.csv`, byte-identical to the S05 `scratch/stub_samples.csv`. B3 changes no output row; it changes what the tools return. The rows move in B4 (metrics) and B5 (allocation).

## Dev rows B3 prepares (tools now return the evidence; output still the stub)

- case_01: tools return Boston ad_13 12 orders on $72 with 3/25 = 12% uninstalls (fails ≤ 10), ad_12 8 on $72 with 1/25 = 4%, ad-limit_01 $55; Seattle ad_13 15 on $90 with 1/30 = 3.33%, ad_12 9 on $90 with secondary-report_04 pending (secondary-report_05 hidden). Ours: [] / $180. Sample: ad_12 scope_110 $55, ad_13 scope_29 $110, $15 unallocated.
- case_12: tools return the 8 eligible rows of D1 (secondary-report_208 and _217 pending; _209 and _218 hidden), scope caps $89 and $75, ineligible scope_41 and scope_102. Ours: [] / $125. Sample: ad_53 scope_101 $75, ad_53 scope_46 $50, $0 unallocated.
- Hand check for case_01 (read-only `sqlite3 -readonly` from dataset/): scopes, deliveries, outcomes, secondary with a `reported_on <= '2026-06-05'` column, limits. Shown in S06; same values as the tools.

## Open items

- Deviation from plan.md §3: `get_brief` and `get_scopes` take no case_id/campaign_id; every tool is bound to its request, so the model cannot read another case (T8). plan.md not edited.
- Peer deliveries: `get_performance` includes every visible delivery of the campaign's peer ads (ads.ad_source = 'peer'), labelled `role: peer`, plus any delivery the question names (`named_in_question`). Needed for case_33 (sample cites delivery_736, not named in the question).
- `get_performance` output: median 5.1k chars, max 31.6k chars per case. Compacting is a B7 cost item.
- Proposed comparisons are matched by their order among proposed tests (they have no comparison_id).
- README sections "comparison results", "evaluator", "cost and nondeterminism" are placeholders until B8.
- `code/evaluation/main.py`, `evaluation.md`, `usage_report.md` are empty placeholders; B8 extends evaluate.py to write them.
- D6 (incentive formula) is reserved, to be written from plan.md §6. D9 and D10 reasons are the agent's; add yours in your words if you want.
- OpenRouter spend so far: $0.000076 (1 call). S06 made no model calls.
