# Status

Updated 2026-12-13, session S05 (b2-scorer). Not committed yet.

## Where we are

B2 (scorer) is done. `code/evaluate.py` scores any output CSV against dataset/sample_output.csv by case_id. Headline = allocation exact match on dev (DECISIONS.md D8). Next: B3, the tools (tools.py).

| Session | Step | State |
|---|---|---|
| S01 | understand the problem | done, committed |
| S02 | explore the data | done, committed |
| S03 | plan v1, decisions D1-D5 | done, committed |
| S04 | B1 skeleton, decision D7 | done, committed (1feb633) |
| S05 | B2 scorer, decision D8 | done, awaiting review and commit |
| next | B3 tools | not started |

## What exists in code/

- `main.py`: entry point. `--dataset`, `--out`, `--cases`, `--check`. Default paths come from main.py's own folder.
- `data.py`: read-only SQLite; `visible(as_of)` (inclusive `<=`, limits also need `effective_on <= as_of`), `latest_report()`, `split_media_path()`.
- `writer.py`: exact header, UTF-8, LF, compact JSON.
- `validate.py`: output CSV against dataset/output_json.md.
- `llm.py`: OpenRouter client with the token ledger (`.cache/ledger.jsonl`).
- `evaluate.py` (new, S05): `score_case(expected_row, actual_row)` compares one case (allocations, decision metrics, comparisons, evidence); `summarize()` adds up. `SPLIT` (plan.md §5) is the one place the dev/holdout split lives. Default shows dev only; `--split holdout|all`, `--show-fails`.
- `tests/`: 46 tests (9 new in `test_evaluate.py`). `requirements.txt`: imageio-ffmpeg==0.6.0. `README.md`: five SUBMISSION.md sections (three filled in B8).

## How to score

```
IDS=$(.venv/bin/python -c "import csv;print(','.join(r['case_id'] for r in csv.DictReader(open('dataset/sample_marketing_requests.csv'))))")
.venv/bin/python code/main.py --cases "$IDS" --out scratch/stub_samples.csv
.venv/bin/python code/evaluate.py --output scratch/stub_samples.csv --show-fails
```

## Last verified (S05)

- `.venv/bin/python -m unittest discover -s code/tests -t code`: 46 tests OK (Python 3.9.6).
- `evaluate.py` on sample_output.csv against itself: 100% on every metric, dev and holdout.
- `validate.py` on `scratch/stub_samples.csv` (37 sample rows): VALID, 0 errors.

## Scores

| Metric | Dev (28) | Holdout (9) |
|---|---|---|
| **Decision exact (headline)** | **2/28 (7.1%)** | **0/9 (0.0%)** |
| Every other metric | 0% | 0% |

B1 stub baseline (spends nothing). The 2 dev hits are case_13 and case_34, whose samples also fund nothing. Holdout was scored once here at my request, on the stub only; from now on it is scored after dev is frozen (plan.md §5, B8).

## Open items

- Proposed comparisons are matched by their order among proposed tests (they have no comparison_id).
- README sections "comparison results", "evaluator", "cost and nondeterminism" are placeholders until B8.
- `code/evaluation/main.py`, `evaluation.md`, `usage_report.md` are empty placeholders; B8 extends evaluate.py to write them.
- D6 (incentive formula) is reserved, to be written from plan.md §6.
- OpenRouter spend so far: $0.000076 (1 call). S05 made no model calls.
