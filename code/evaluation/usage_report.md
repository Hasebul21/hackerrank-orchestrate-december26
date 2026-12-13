# Token usage and cost

Run `s12-d19-full-500`: the full run that wrote the submitted `output.csv` (500 requests). Every line comes from the call ledger (`.cache/ledger.jsonl`, one JSON line per model call, written by `code/llm.py`). Prices per million tokens (DECISIONS.md D17): `anthropic/claude-haiku-5.5` input $0.10, cache reads $0.010, cache writes $0.125, output $0.50. OpenRouter's own reported cost is shown next to ours.

| Provider | Model | Calls | Failed calls | Input tokens | of which cache reads | of which cache writes | Output tokens | Total tokens | Cost (ours) | Cost (OpenRouter) |
|---|---|---|---|---|---|---|---|---|---|---|
| OpenRouter | `anthropic/claude-haiku-5.5` | 2080 | 0 | 19753841 | 16393500 | 3355027 | 1926261 | 21680102 | $1.5470 | $1.5470 |

## Per request (500 requests)

| | Value |
|---|---|
| Model calls per request | 4.16 |
| Input tokens per request | 39508 |
| Output tokens per request | 3853 |
| Total tokens per request | 43360 |
| Estimated cost per request | $0.0031 |
| **Estimated total cost** | **$1.5470** |

Total tokens: 21680102 (19753841 input + 1926261 output). Cache reads were 83.0% of input tokens.
