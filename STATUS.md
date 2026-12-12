# Status

Updated 2026-12-13, session S04 (b1-skeleton). Not committed yet.

## Where we are

B1 (skeleton) is done. The pipeline runs end to end on all 500 scored cases with a baseline that spends nothing (DECISIONS.md D7). Next: B2, the scorer (evaluate.py).

| Session | Step | State |
|---|---|---|
| S01 | understand the problem | done, committed |
| S02 | explore the data | done, committed |
| S03 | plan v1, decisions D1-D5 | done, committed |
| S04 | B1 skeleton, decision D7 | done, awaiting review and commit |
| next | B2 scorer | not started |

## What exists in code/

- `main.py`: entry point. `--dataset`, `--out`, `--cases`, `--check`. Default paths come from main.py's own folder.
- `data.py`: read-only SQLite; `visible(as_of)` (inclusive `<=`, limits also need `effective_on <= as_of`), `latest_report()`, `split_media_path()`.
- `writer.py`: exact header, UTF-8, LF, compact JSON.
- `validate.py`: output CSV against dataset/output_json.md.
- `llm.py`: OpenRouter client with the token ledger (`.cache/ledger.jsonl`).
- `tests/`: 37 tests. `requirements.txt`: imageio-ffmpeg==0.6.0. `README.md`: five SUBMISSION.md sections (three filled in B8).

## Last verified (S04)

- `.venv/bin/python -m unittest discover -s code/tests -t code`: 37 tests OK (Python 3.9.6).
- `.venv/bin/python code/main.py --check`: all checks passed (case_50 2 ad limits, ad-limit_10 in force; case_62 ad-limit_139 not in force; case_43 outcome-report_1643 visible; case_76 count 288).
- `.venv/bin/python code/validate.py`: VALID, 500 rows, 0 errors.
- `.venv/bin/python code/llm.py --ping`: one call, 22 tokens, $0.000076 (ledger line 1).
- Fresh `uv venv --python 3.9`: imageio-ffmpeg 0.6.0 installs, its ffmpeg is version 7.1.

## Scores

None yet. B2 builds the scorer. The baseline is expected to score low on allocations (it spends nothing) but its `unallocated_budget_usd` equals the budget.

## Open items

- README sections "comparison results", "evaluator", "cost and nondeterminism" are placeholders until B8.
- `code/evaluation/main.py`, `evaluation.md`, `usage_report.md` are empty placeholders from before S04.
- D6 (incentive formula) is reserved, to be written from plan.md §6.
- OpenRouter spend so far: $0.000076 (1 call).
