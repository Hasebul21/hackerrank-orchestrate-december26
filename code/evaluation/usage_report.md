# Token usage and cost

Run `s11-haiku-full-500`: the full run that wrote the submitted `output.csv` (500 requests). Every line comes from the call ledger (`.cache/ledger.jsonl`, one JSON line per model call, written by `code/llm.py`). Prices per million tokens (DECISIONS.md D5): `anthropic/claude-haiku-5.5` input $0.10, cache reads $0.010, cache writes $0.125, output $0.50. OpenRouter's own reported cost is shown next to ours.

| Provider | Model | Calls | Failed calls | Input tokens | of which cache reads | of which cache writes | Output tokens | Total tokens | Cost (ours) | Cost (OpenRouter) |
|---|---|---|---|---|---|---|---|---|---|---|
| OpenRouter | `anthropic/claude-haiku-5.5` | 2356 | 0 | 21693398 | 18233321 | 3454201 | 2213402 | 23906800 | $1.7214 | $1.7214 |

## Per request (500 requests)

| | Value |
|---|---|
| Model calls per request | 4.71 |
| Input tokens per request | 43387 |
| Output tokens per request | 4427 |
| Total tokens per request | 47814 |
| Estimated cost per request | $0.0034 |
| **Estimated total cost** | **$1.7214** |

Total tokens: 23906800 (21693398 input + 2213402 output). Cache reads were 84.1% of input tokens.
