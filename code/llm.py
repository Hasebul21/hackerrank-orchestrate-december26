"""OpenRouter chat client (stdlib only) with a token ledger.

Every call, successful or not, appends one JSON line to the ledger
(default `.cache/ledger.jsonl` at the repo root). evaluation/usage_report.md is
built from it in B8. The API key is read from the environment and never written
to the ledger or printed.

Model and prices: DECISIONS.md D5. Model ID from OPENROUTER_MODEL, key from
OPENROUTER_API_KEY. If they are not in the environment, they are read from the
repo-root `.env` (git-ignored).

One test call:
    .venv/bin/python code/llm.py --ping
"""
import argparse
import datetime
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.normpath(os.path.join(HERE, ".."))
DEFAULT_LEDGER = os.path.join(REPO_ROOT, ".cache", "ledger.jsonl")
ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
# USD per million tokens: (input, output, cache read, 5-minute cache write).
# D5: Sonnet 5.5 $2 / $10, cache reads 0.05x, writes 1.25x (S11).
# S11, the user's switch for cost: Haiku 5.5 $0.10 / $0.50 (checked against OpenRouter's
# cost on the first call); cache reads 0.1x and writes 1.25x of input.
PRICES = {
    "anthropic/claude-sonnet-5.5": (2.0, 10.0, 0.10, 2.50),
    "anthropic/claude-haiku-5.5": (0.10, 0.50, 0.01, 0.125),
}
DEFAULT_MODEL_PRICES = PRICES["anthropic/claude-sonnet-5.5"]
TIMEOUT_S = 120


class LLMConfigError(Exception):
    pass


def load_env(path=os.path.join(REPO_ROOT, ".env")):
    """Set OPENROUTER_* variables from a KEY=VALUE file, without overriding the environment."""
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key.startswith("export "):
                key = key[len("export "):].strip()
            value = value.strip().strip('"').strip("'")
            if key.startswith("OPENROUTER_") and key not in os.environ:
                os.environ[key] = value


def cost_usd(prompt_tokens, completion_tokens, cached_tokens=0, cache_write_tokens=0, model=None):
    # type: (int, int, int, int, Optional[str]) -> Optional[float]
    """prompt_tokens counts every input token, cached and written ones included.
    None for a model with no price row (the ledger then keeps OpenRouter's cost only)."""
    if model is not None and model not in PRICES:
        return None
    p_in, p_out, p_read, p_write = PRICES.get(model, DEFAULT_MODEL_PRICES)
    fresh = max(prompt_tokens - cached_tokens - cache_write_tokens, 0)
    return round(fresh * p_in / 1e6 + cached_tokens * p_read / 1e6
                 + cache_write_tokens * p_write / 1e6 + completion_tokens * p_out / 1e6, 8)


_LEDGER_LOCK = threading.Lock()  # B8: one line at a time from parallel workers


def _append(ledger_path, entry):
    folder = os.path.dirname(ledger_path)
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    line = json.dumps(entry, separators=(",", ":"), ensure_ascii=False) + "\n"
    with _LEDGER_LOCK:
        with open(ledger_path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(line)


def chat(messages, purpose, case_id=None, max_tokens=1024, ledger_path=DEFAULT_LEDGER,
         extra=None, opener=urllib.request.urlopen):
    # type: (List[Dict], str, Optional[str], int, str, Optional[Dict], object) -> Dict
    """Send one chat completion. Returns {'text', 'response', 'ledger'}.

    `opener` is injectable so tests run without the network.
    """
    load_env()
    key = os.environ.get("OPENROUTER_API_KEY")
    model = os.environ.get("OPENROUTER_MODEL")
    if not key or not model:
        raise LLMConfigError("OPENROUTER_API_KEY and OPENROUTER_MODEL must be set (see code/.env.example)")

    body = {"model": model, "messages": messages, "max_tokens": max_tokens,
            "usage": {"include": True}}
    if extra:
        body.update(extra)
    request = urllib.request.Request(
        ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})

    entry = {
        "ts": datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "purpose": purpose, "case_id": case_id, "model_requested": model,
    }
    started = time.time()
    try:
        with opener(request, timeout=TIMEOUT_S) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        entry.update({"ok": False, "error": "HTTP %d" % exc.code,
                      "latency_ms": int((time.time() - started) * 1000),
                      "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0})
        _append(ledger_path, entry)
        raise
    except (urllib.error.URLError, OSError, ValueError) as exc:
        entry.update({"ok": False, "error": type(exc).__name__,
                      "latency_ms": int((time.time() - started) * 1000),
                      "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0})
        _append(ledger_path, entry)
        raise

    usage = payload.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    details = usage.get("prompt_tokens_details") or {}
    cached = int(details.get("cached_tokens") or 0)
    written = int(details.get("cache_write_tokens") or 0)
    entry.update({
        "ok": True,
        "generation_id": payload.get("id"),
        "model": payload.get("model"),
        "latency_ms": int((time.time() - started) * 1000),
        "prompt_tokens": prompt_tokens,
        "cached_tokens": cached,
        "cache_write_tokens": written,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "cost_usd": cost_usd(prompt_tokens, completion_tokens, cached, written,
                             payload.get("model") or model),
        "openrouter_cost_usd": usage.get("cost"),
    })
    _append(ledger_path, entry)
    choices = payload.get("choices") or [{}]
    text = ((choices[0].get("message") or {}).get("content")) or ""
    return {"text": text, "response": payload, "ledger": entry}


def main(argv=None):
    parser = argparse.ArgumentParser(description="OpenRouter client")
    parser.add_argument("--ping", action="store_true", help="send one short test call")
    parser.add_argument("--ledger", default=DEFAULT_LEDGER)
    args = parser.parse_args(argv)
    if not args.ping:
        parser.print_help()
        return 0
    try:
        result = chat([{"role": "user", "content": "Reply with the single word: pong"}],
                      purpose="ping", max_tokens=16, ledger_path=args.ledger)
    except LLMConfigError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    except Exception as exc:  # the ledger already has the failed call
        print("error: call failed (%s); see %s" % (type(exc).__name__, args.ledger),
              file=sys.stderr)
        return 1
    print("reply: %r" % result["text"].strip())
    print("ledger: " + json.dumps(result["ledger"], separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
