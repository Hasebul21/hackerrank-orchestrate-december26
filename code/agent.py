"""Runtime model agent for one request (plan.md B7; my decision in S10: option A).

The model (D5, OpenRouter) calls the read-only tools in tools.py, records
question facts with verbatim quotes, calls compute_plan, and submits a text
draft with `submit_draft`. Code fills every computed column itself
(`build_row`); the model's text only fills creative recommendations, the words
of comparisons, evidence notes and the rationale. verify.verify_draft() gates
the draft: one retry with the verifier's errors, then the code-only row
(`code_row`, the same as `main.py` without --agent, plus any facts the model
recorded and the code accepted).

Each case writes code/traces/<case_id>.json: messages, tool calls and results
(images as file paths), verifier results, tokens and the fallback flag. Before
saving, the trace is scanned for the API key's value and for "sk-or-"; a hit
raises and the run stops.
"""
import copy
import json
import os
import time
import urllib.error
from typing import Callable, Dict, List, Optional

import evidence
import llm
import verify
from tools import TOOL_SCHEMAS, Tools, _tool, image_part

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
PROMPT_PATH = os.path.join(CODE_DIR, "prompts", "agent_system.md")
DEFAULT_TRACE_DIR = os.path.join(CODE_DIR, "traces")
MAX_TURNS = 12
MAX_SUBMITS = 2          # first try + one retry with the verifier's errors
MAX_TOKENS = 4096
MAX_IMAGES = 8           # per get_creative call
HTTP_RETRIES = (2, 6)    # seconds to wait before retry 1 and 2 on 429 / 5xx / network
REQUEST_FIELDS = ("case_id", "campaign_id", "question", "as_of", "decision_deadline", "budget_usd",
                  "objective", "success_event", "outcome_value_usd", "incentive_cost_usd",
                  "secondary_metric", "secondary_operator", "secondary_limit_pct")
ANALYZED_TEXT = ("varied", "held_fixed", "finding")
PROPOSED_TEXT = ("arms", "varied", "held_fixed", "decision_rule")
CREATIVE_KEYS = ("ad_variant_id", "element", "proposed_change", "reference", "reason", "source_id")

_STR_LIST = {"type": "array", "items": {"type": "string"}}
SUBMIT_SCHEMA = _tool(
    "submit_draft",
    "Submit the text of the plan. Code adds allocations, metrics and test numbers itself.",
    {"creative_recommendations": {"type": "array", "items": {"type": "object", "properties": {
        "ad_variant_id": {"type": ["string", "null"]}, "element": {"type": "string"},
        "proposed_change": {"type": "string"}, "reference": {"type": "string"},
        "reason": {"type": "string"}, "source_id": {"type": "string"}},
        "required": ["ad_variant_id", "element", "proposed_change"]}},
     "comparisons": {"type": "array", "items": {"type": "object", "properties": {
         "status": {"type": "string", "enum": ["analyzed", "proposed"]},
         "comparison_id": {"type": ["string", "null"]}, "arms": _STR_LIST, "varied": _STR_LIST,
         "held_fixed": _STR_LIST, "finding": {"type": "string"},
         "decision_rule": {"type": "string"}}, "required": ["status", "comparison_id"]}},
     "evidence_refs": {"type": "array", "items": {"type": "object", "properties": {
         "source_id": {"type": "string"}, "detail": {"type": "string"}},
         "required": ["source_id", "detail"]}},
     "rationale": {"type": "string"}},
    ["creative_recommendations", "comparisons", "evidence_refs", "rationale"])
AGENT_TOOLS = TOOL_SCHEMAS + [SUBMIT_SCHEMA]


class SecretInTrace(Exception):
    pass


def system_prompt():
    with open(PROMPT_PATH, encoding="utf-8") as fh:
        return fh.read()


def user_message(request):
    req = {k: request.get(k) for k in REQUEST_FIELDS}
    return ("Plan this request. Use the tools, then call submit_draft.\n<request>\n%s\n</request>"
            % json.dumps(req, ensure_ascii=False, indent=1))


# ---- rows ------------------------------------------------------------------------

def code_rationale(plan):
    """Code-only rationale from the booking steps (B5); the fallback text."""
    parts = ["%s in %s $%s (stopped by %s)" % (s["ad_variant_id"], s["scope_id"], s["usd"],
                                                s["stopped_by"])
             for s in plan["booking_steps"] if s["usd"]]
    text = ("Booked " + "; ".join(parts) + "." if parts else "No ad passes, so nothing is booked.")
    if plan["unallocated_budget_usd"]:
        text += " $%s stays unallocated: no other passing ad has room." % plan["unallocated_budget_usd"]
    if plan.get("missing_value_sentence"):  # S11: say the question-given value was not applied
        text += " " + plan["missing_value_sentence"]
    if plan.get("rationale_sentence"):  # D13: what to test when the question did not ask
        text += " " + plan["rationale_sentence"]
    return text


def code_row(request, plan, rationale=None):
    """Every computed column from the plan; no model text."""
    return {
        "case_id": request["case_id"],
        "allocations_json": plan["allocations"],
        "unallocated_budget_usd": plan["unallocated_budget_usd"],
        "decision_metrics_json": plan["decision_metrics"],
        "creative_recommendations_json": [],
        "comparisons_json": plan["comparisons"],
        "evidence_refs_json": list(plan.get("evidence_refs", [])),
        "rationale": rationale if rationale is not None else code_rationale(plan),
    }


def merge_comparisons(code_rows, drafted):
    # type: (List[Dict], List[Dict]) -> List[Dict]
    """The code's comparison rows, with the model's words where it gave them.
    IDs, status, arm IDs of analyzed tests and every number stay the code's."""
    by_id = {c.get("comparison_id"): c for c in drafted
             if isinstance(c, dict) and c.get("status") == "analyzed"}
    proposed = [c for c in drafted if isinstance(c, dict) and c.get("status") == "proposed"]
    out = []
    for row in code_rows:
        row = dict(row)
        if row["status"] == "analyzed":
            src, keys = by_id.get(row["comparison_id"]), ANALYZED_TEXT
        else:
            src, keys = (proposed.pop(0) if proposed else None), PROPOSED_TEXT
        for k in keys:
            if src is not None and src.get(k) not in (None, "", []):
                row[k] = src[k]
        out.append(row)
    return out


def build_row(request, plan, draft):
    # type: (Dict, Dict, Dict) -> Dict
    """Option A: code columns from the plan, text columns from the draft."""
    row = code_row(request, plan, rationale=draft["rationale"].strip())
    row["creative_recommendations_json"] = [
        {k: c[k] for k in CREATIVE_KEYS if k in c and (c[k] is not None or k == "ad_variant_id")}
        for c in draft["creative_recommendations"]]
    row["comparisons_json"] = merge_comparisons(plan["comparisons"], draft["comparisons"])
    row["evidence_refs_json"] = evidence.merge(
        [{"source_id": e["source_id"], "detail": e["detail"]} for e in draft["evidence_refs"]],
        plan.get("evidence_refs", []))
    return row


# ---- model calls -----------------------------------------------------------------

CACHE = {"type": "ephemeral"}  # 5-minute TTL; calls of one case start seconds apart


def cache_marked(messages):
    # type: (List[Dict]) -> List[Dict]
    """A copy of `messages` with two prompt-cache breakpoints (S11): the end of the
    static system prompt (tools + system, the same for every case) and the last
    message (the growing conversation, so the next turn reads it back). The
    stored messages and the trace stay unmarked."""
    out = [dict(m) for m in messages]
    for i in sorted({0, len(out) - 1}):
        m = out[i]
        content = m.get("content")
        if isinstance(content, str) and content:
            m["content"] = [{"type": "text", "text": content, "cache_control": CACHE}]
        elif isinstance(content, list) and content:
            parts = [dict(p) for p in content]
            parts[-1]["cache_control"] = CACHE
            m["content"] = parts
    return out


def _call_model(chat_fn, messages, case_id, purpose):
    messages = cache_marked(messages)
    last = None
    for wait in (0,) + HTTP_RETRIES:
        if wait:
            time.sleep(wait)
        try:
            return chat_fn(messages, purpose=purpose, case_id=case_id, max_tokens=MAX_TOKENS,
                           extra={"tools": AGENT_TOOLS, "tool_choice": "auto",
                                  "temperature": 0})
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code != 429 and exc.code < 500:
                raise
        except (urllib.error.URLError, OSError) as exc:
            last = exc
    raise last


def _parse_args(raw):
    if isinstance(raw, dict):
        return raw, None
    try:
        args = json.loads(raw or "{}")
    except ValueError as exc:
        return None, "arguments are not valid JSON: %s" % exc
    return (args, None) if isinstance(args, dict) else (None, "arguments must be a JSON object")


def run_case(ds, request, chat_fn=llm.chat, trace_dir=DEFAULT_TRACE_DIR, purpose="agent",
             max_turns=MAX_TURNS):
    # type: (object, Dict, Callable, Optional[str], str, int) -> Dict
    """Run the agent on one request. Returns {"row", "trace"}; never raises on a
    bad draft (falls back to code), but does raise SecretInTrace."""
    tools = Tools(ds, request)
    messages = [{"role": "system", "content": system_prompt()},
                {"role": "user", "content": user_message(request)}]
    image_files = {}  # data URL -> file path, so the trace stores paths, not bytes
    trace = {"case_id": request["case_id"], "model": os.environ.get("OPENROUTER_MODEL"),
             "turns": 0, "calls": [], "tool_calls": [], "verifier": [], "fallback": False,
             "fallback_reason": None,
             "tokens": {"prompt": 0, "cached": 0, "cache_write": 0, "completion": 0},
             "cost_usd": 0.0}
    started = time.time()
    row, submits, nudged = None, 0, False

    for turn in range(max_turns):
        trace["turns"] = turn + 1
        try:
            result = _call_model(chat_fn, messages, request["case_id"], purpose)
        except Exception as exc:  # network or HTTP after retries: code fallback
            trace["fallback_reason"] = "model call failed: %s" % type(exc).__name__
            break
        led = result["ledger"]
        trace["calls"].append({k: led.get(k) for k in ("generation_id", "model", "latency_ms",
                                                       "prompt_tokens", "cached_tokens",
                                                       "cache_write_tokens", "completion_tokens",
                                                       "cost_usd")})
        trace["tokens"]["prompt"] += led.get("prompt_tokens") or 0
        trace["tokens"]["completion"] += led.get("completion_tokens") or 0
        trace["tokens"]["cached"] += led.get("cached_tokens") or 0
        trace["tokens"]["cache_write"] += led.get("cache_write_tokens") or 0
        trace["cost_usd"] = round(trace["cost_usd"] + (led.get("cost_usd") or 0.0), 8)
        choice = (result["response"].get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        calls = msg.get("tool_calls") or []
        messages.append({"role": "assistant", "content": msg.get("content") or None,
                         **({"tool_calls": calls} if calls else {})})
        if not calls:
            if nudged:
                trace["fallback_reason"] = "model stopped without submit_draft"
                break
            nudged = True
            messages.append({"role": "user", "content": "Call submit_draft with your draft."})
            continue

        images = []
        done = False
        for tc in calls:
            fn = (tc.get("function") or {})
            name = fn.get("name")
            args, err = _parse_args(fn.get("arguments"))
            if err:
                content = {"error": err}
            elif name == "submit_draft":
                submits += 1
                plan = tools.compute_plan()
                errors = verify.verify_draft(args, plan, tools)
                trace["verifier"].append({"attempt": submits, "errors": errors})
                if not errors:
                    row = build_row(request, plan, args)
                    content = {"accepted": True}
                    done = True
                elif submits >= MAX_SUBMITS:
                    content = {"accepted": False, "errors": errors}
                    trace["fallback_reason"] = "verifier rejected %d drafts" % submits
                    done = True
                else:
                    content = {"accepted": False, "errors": errors,
                               "instruction": "Fix exactly these points and call submit_draft "
                                              "again. This is the last try."}
            else:
                content = tools.call(name, args)
                if name == "compute_plan" and isinstance(content, dict):
                    # code merges its own refs after the draft (S11); not sent to the model
                    content = {k: v for k, v in content.items() if k != "evidence_refs"}
                if name == "get_creative" and isinstance(content, dict) and content.get("images"):
                    for im in content["images"][:MAX_IMAGES]:
                        part = image_part(im["file"])
                        image_files[part["image_url"]["url"]] = im["file"]
                        images.append((im, part))
                    content = dict(content, images=[
                        {"source": im["source"], "time_s": im["time_s"],
                         "segment_ids": im["segment_ids"], "segment_s": im.get("segment_s")}
                        for im in content["images"]])
            trace["tool_calls"].append({"turn": turn + 1, "name": name, "arguments": args
                                        if args is not None else fn.get("arguments")})
            messages.append({"role": "tool", "tool_call_id": tc.get("id"),
                             "content": json.dumps(content, separators=(",", ":"),
                                                   ensure_ascii=False, default=str)})
        if images:
            parts = [{"type": "text", "text": "Images from get_creative, in order: " + "; ".join(
                _image_label(im) for im, _ in images)}]
            messages.append({"role": "user", "content": parts + [p for _, p in images]})
        if done:
            break
    else:
        trace["fallback_reason"] = "no accepted draft in %d turns" % max_turns

    if row is None:
        trace["fallback"] = True
        trace["fallback_reason"] = trace["fallback_reason"] or "no accepted draft"
        row = code_row(request, tools.compute_plan())
    trace["question_facts"] = tools.facts
    trace["seconds"] = round(time.time() - started, 1)
    trace["messages"] = _trace_messages(messages, image_files)
    trace["row"] = row
    if trace_dir:
        save_trace(trace, trace_dir)
    return {"row": row, "trace": trace}


def _image_label(im):
    """e.g. "media/x.mp4 frame at 5.9 s, the middle of video-segment_473 (4.0-7.8 s)"."""
    if im["time_s"] is None:
        return "%s (image)" % im["source"]
    if im.get("segment_s"):
        return "%s frame at %s s, the middle of %s (%s-%s s)" % (
            im["source"], im["time_s"], ", ".join(im["segment_ids"]), im["segment_s"][0],
            im["segment_s"][1])
    return "%s frame at %s s (no segment report)" % (im["source"], im["time_s"])


# ---- traces ----------------------------------------------------------------------

def _trace_messages(messages, image_files):
    out = copy.deepcopy(messages)
    for m in out:
        if isinstance(m.get("content"), list):
            m["content"] = [{"type": "image_file", "path": image_files.get(
                p["image_url"]["url"], "(image)")} if p.get("type") == "image_url" else p
                for p in m["content"]]
    return out


def check_no_secret(text):
    # type: (str) -> None
    key = os.environ.get("OPENROUTER_API_KEY")
    if (key and key in text) or "sk-or-" in text:
        raise SecretInTrace("an API key pattern was found in a trace; the run stops")


def save_trace(trace, trace_dir):
    text = json.dumps(trace, indent=1, ensure_ascii=False, default=str)
    check_no_secret(text)
    os.makedirs(trace_dir, exist_ok=True)
    path = os.path.join(trace_dir, "%s.json" % trace["case_id"])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text + "\n")
    os.replace(tmp, path)
    return path


# ---- ledger summary --------------------------------------------------------------

def ledger_summary(ledger_path, purpose):
    # type: (str, str) -> Dict
    """Calls, tokens and cost of one run (all ledger lines with this purpose)."""
    s = {"calls": 0, "failed_calls": 0, "prompt_tokens": 0, "cached_tokens": 0,
         "cache_write_tokens": 0, "completion_tokens": 0,
         "cost_usd": 0.0, "openrouter_cost_usd": 0.0, "cases": set(), "latency_ms": 0}
    if not os.path.isfile(ledger_path):
        return s
    with open(ledger_path, encoding="utf-8") as fh:
        for line in fh:
            e = json.loads(line)
            if e.get("purpose") != purpose:
                continue
            s["calls"] += 1
            s["failed_calls"] += 0 if e.get("ok") else 1
            s["prompt_tokens"] += e.get("prompt_tokens") or 0
            s["completion_tokens"] += e.get("completion_tokens") or 0
            s["cached_tokens"] += e.get("cached_tokens") or 0
            s["cache_write_tokens"] += e.get("cache_write_tokens") or 0
            s["cost_usd"] += e.get("cost_usd") or 0.0
            s["openrouter_cost_usd"] += e.get("openrouter_cost_usd") or 0.0
            s["latency_ms"] += e.get("latency_ms") or 0
            if e.get("case_id"):
                s["cases"].add(e["case_id"])
    return s
