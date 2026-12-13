"""Deterministic gate for the model's draft (B7, my decision in S10: option A).

The model writes text only: creative recommendations, the wording of comparisons
(varied, held_fixed, finding; for a proposed test also arms and decision_rule),
evidence notes and the rationale. Code owns every number: allocations,
unallocated budget, decision metrics and test cost and fits fields come from
`Tools.compute_plan()` and are inserted by `agent.build_row()`, never by the model.

`verify_draft()` checks the text against the records. Each error starts with the
rule ID, so a rejection names the rule (plan.md B7):

  S1  schema: the draft has the four fields with the right types
  R1  every source_id and every record ID written in the text is a record this
      case can see at as_of (T2: secondary-report_05 is rejected for case_01)
  R2  every number in the text is a computed value, a record value, the
      question's own number, or a ratio, percent, difference or sum of two of them
      (plan.md §3: the model may restate a number but cannot set one)
  C1  a creative names a client ad of this campaign, or null for a new ad
  C2  no claim about an element the ad does not have (T7: ad_116 has no copy)
  C3  a timestamp range starts and ends on visible video segment bounds of that ad,
      each within C3_TOLERANCE_MS (D18: a time written to 0.1 s, 00:33.0 for 33011 ms)
  C4  quoted copy in `reference` is in that ad's copy or CTA (T18)
  K1  comparison text maps onto a comparison the code wrote; no new rows
  K2  an analyzed test lists every changed element in `varied` (T14)
  K3  a proposed decision_rule names the secondary limit
  T1  the rationale carries the code's D13 sentence when there is one
  T2  money unallocated or a pending result: the rationale says what would change the plan
  T3  the rationale stays short (samples: 2-4 sentences)
  T4  the code's missing-value sentence when a question-given value is missing (S11)
  T5  one-block question (D19): the rationale names the booked block's ad and its amount
"""
import bisect
import re
from typing import Dict, List, Optional, Set

ID_RE = re.compile(r"\b(?:case|campaign|scope|ad|delivery|outcome-report|secondary-report|"
                   r"ad-limit|ab-test|video-segment|arm)_\d+\b")
_ID_ANY = re.compile(r"\b[a-z]+(?:-[a-z]+)*_\d+\b")
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_MONTHS = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_MONTH_DATE = re.compile(r"\b%s\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?\b|\b\d{1,2}(?:st|nd|rd|th)?"
                         r"\s+%s(?:,?\s+\d{4})?" % (_MONTHS, _MONTHS))
_TIMESTAMP = re.compile(r"\b\d{1,2}:\d{2}(?:\.\d+)?\b")
C3_TOLERANCE_MS = 50  # D18: half of 0.1 s, so a bound rounded to one decimal still matches
_TS_RANGE = re.compile(r"(\d{1,2}):(\d{2}(?:\.\d+)?)\s*[–—-]\s*(\d{1,2}):(\d{2}(?:\.\d+)?)")
_NUMBER = re.compile(r"(?<![\w.])[-−]?\d[\d,]*(?:\.\d+)?")
_QUOTED = re.compile(r"[\"“]([^\"“”]{3,})[\"”]")
_CHANGE = re.compile(r"\b(?:would|could|might|can)\s+change\b|\brevisit\b|\bswitch only if\b|"
                     r"\bfund it only if\b|\bonce\b.{0,80}\b(?:settles?|lands?|arrives?|reports?)\b",
                     re.I)
ALWAYS_OK = set(range(0, 11)) | {100}  # "two arms", "one sentence", "per 100"
COPY_WORDS = ("copy", "headline", "text", "line", "caption", "wording", "body")
CTA_WORDS = ("cta", "call to action", "button")
MEDIA_WORDS = ("video", "image", "shot", "scene", "frame", "visual", "photo", "opening",
               "thumbnail", "still")
MAX_RATIONALE_CHARS = 900
MAX_RATIONALE_SENTENCES = 6


def _norm(text):
    text = (text or "").replace("“", '"').replace("”", '"').replace("’", "'")
    return re.sub(r"\s+", " ", text).strip()


# ---- what the case can see -----------------------------------------------------

def known_ids(tools):
    # type: (object) -> Set[str]
    """Every record ID visible to this case at as_of, through the same tools the
    model uses. Nothing here comes from the model."""
    ids = {tools.case_id, tools.req["campaign_id"]}
    ids.update(s["scope_id"] for s in tools.get_scopes()["scopes"])
    for d in tools.get_performance()["deliveries"]:
        ids.update([d["delivery_id"], d["ad_id"], d["scope_id"]])
        for step in d["funnel"]:
            if step.get("report_id"):
                ids.add(step["report_id"])
        for item in [d["primary"], d["secondary"]] + d["other_outcome_events"]:
            if item:
                ids.add(item["report_id"])
                ids.update(item.get("earlier_snapshots") or [])
        ids.update(x["report_id"] for x in d["secondary_ignored"])
    for lim in tools.get_limits()["limits"]:
        ids.add(lim["limit_id"])
        ids.update(lim["replaces"])
    for t in tools.get_ab_tests()["comparisons"]:
        ids.add(t["comparison_id"])
        ids.update(a["arm_id"] for a in t["arms"])
    for ad_id in tools._ads:
        ids.add(ad_id)
        ids.update(s["segment_report_id"] for s in segments(tools, ad_id))
    return ids


def segments(tools, ad_id):
    """Visible video segments of one ad, cached on this case's Tools object (never
    in a module-level cache, so one case cannot see another's: T8)."""
    cache = tools.__dict__.setdefault("_segments_cache", {})
    if ad_id not in cache:
        cache[ad_id] = tools.get_creative(ad_id).get("video_segments") or []
    return cache[ad_id]


def _leaves(obj, out, strings=True):
    """Numbers in obj: numeric values, and (strings=True) numbers written in text,
    such as "$9.20" in a limit reason or "$22 per arm" in the question."""
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.append(float(obj))
    elif isinstance(obj, str):
        if strings:
            out.extend(numbers_in(obj, strip=False))
    elif isinstance(obj, dict):
        for v in obj.values():
            _leaves(v, out, strings)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _leaves(v, out, strings)


def _pairs(values, out):
    vals = sorted(set(v for v in values if v is not None))
    for a in vals:
        for b in vals:
            if b:
                out.add(a / b)
                out.add(100.0 * a / b)
            out.add(a - b)
            out.add(a + b)


def _records(obj, out):
    """Small dicts (one delivery, one metric row, one segment) are the records
    whose numbers may be combined."""
    if isinstance(obj, dict):
        leaves = []
        _leaves(obj, leaves, strings=False)
        if len(leaves) <= 40:
            if len(leaves) >= 2:
                out.append(leaves)
            return  # its children are subsets of this record
        for v in obj.values():
            _records(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _records(v, out)


def allowed_numbers(tools, plan):
    # type: (object, Dict) -> List[float]
    """Sorted numbers the text may use. Built from the request row, the question,
    the brief, every tool result and the plan; plus, inside each record, ratios,
    percents, differences and sums; plus the same across the plan's headline
    numbers (metric values, spends, outcomes, allocations, caps, limits)."""
    sources = [dict(tools.req), tools.get_brief(), tools.get_scopes(), tools.get_performance(),
               tools.get_limits(), tools.get_ab_tests(),
               {k: v for k, v in plan.items() if k != "evidence_refs"}]  # code text, not a source
    sources += [tools.get_creative(a) for a in tools._ads]
    flat = []  # type: List[float]
    _leaves(sources, flat)
    allowed = set(flat)
    recs = []  # type: List[List[float]]
    _records(sources, recs)
    for leaves in recs:
        _pairs(leaves, allowed)
    head = [tools.req["budget_usd"], plan["unallocated_budget_usd"]]
    head.append(sum(a["allocation_usd"] for a in plan["allocations"]))
    head += [a["allocation_usd"] for a in plan["allocations"]]
    for r in plan["decision_metrics"]:
        head += [r["primary"].get("value"), r["secondary"].get("value"), r.get("spend_usd"),
                 r.get("qualifying_outcomes"), r["secondary"].get("limit")]
    head += [s["max_spend_usd"] for s in tools.get_scopes()["scopes"]]
    head += [l["max_spend_usd"] for l in tools.get_limits()["limits"]]
    _pairs([h for h in head if isinstance(h, (int, float)) and not isinstance(h, bool)], allowed)
    allowed.update(float(x) for x in ALWAYS_OK)
    return sorted(allowed)


def numbers_in(text, strip=True):
    # type: (str, bool) -> List[float]
    """Numbers written in text. With strip=True, record IDs, dates, years and
    timestamps are removed first: they are checked by R1 and C3, not R2."""
    text = text or ""
    if strip:
        for pat in (_ID_ANY, _ISO_DATE, _MONTH_DATE, _TIMESTAMP):
            text = pat.sub(" ", text)
        text = re.sub(r"\b20\d\d\b", " ", text)
    out = []
    for m in _NUMBER.finditer(text):
        raw = m.group(0).replace(",", "").replace("−", "-")
        try:
            out.append(float(raw))
        except ValueError:
            continue
    return out


def _decimals(raw):
    return len(raw.split(".")[1]) if "." in raw else 0


def ungrounded(text, allowed):
    # type: (str, List[float]) -> List[str]
    """Numbers in text that no allowed value rounds to (to the decimals written)."""
    bad = []
    clean = text or ""
    for pat in (_ID_ANY, _ISO_DATE, _MONTH_DATE, _TIMESTAMP):
        clean = pat.sub(" ", clean)
    clean = re.sub(r"\b20\d\d\b", " ", clean)
    for m in _NUMBER.finditer(clean):
        raw = m.group(0).replace(",", "").replace("−", "-")
        try:
            x = float(raw)
        except ValueError:
            continue
        tol = 0.5 * 10 ** (-_decimals(raw)) + 1e-9
        ok = False
        for v in (x, abs(x)):
            i = bisect.bisect_left(allowed, v - tol)
            if i < len(allowed) and allowed[i] <= v + tol:
                ok = True
                break
        if not ok:
            bad.append(m.group(0))
    return bad


# ---- the function to trace in the interview -------------------------------------

def verify_draft(draft, plan, tools):
    # type: (Dict, Dict, object) -> List[str]
    """Check one draft against the case's records and the code's plan.

    Returns a list of errors, each starting with its rule ID; [] means accepted.
    """
    errors = []  # type: List[str]
    for key, kind in (("creative_recommendations", list), ("comparisons", list),
                      ("evidence_refs", list), ("rationale", str)):
        if not isinstance(draft.get(key), kind):
            errors.append("S1 %s must be a %s" % (key, kind.__name__))
    if errors:
        return errors

    known = known_ids(tools)
    allowed = allowed_numbers(tools, plan)
    texts = []  # (where, text) pairs checked by R1 and R2

    # creative recommendations
    for i, c in enumerate(draft["creative_recommendations"]):
        at = "creative_recommendations[%d]" % i
        if not isinstance(c, dict):
            errors.append("S1 %s must be an object" % at)
            continue
        ad_id = c.get("ad_variant_id")
        for k in ("element", "proposed_change"):
            if not isinstance(c.get(k), str) or not c.get(k).strip():
                errors.append("S1 %s.%s must be a non-empty string" % (at, k))
        for k in ("reference", "reason", "source_id"):
            if c.get(k) is not None and not isinstance(c.get(k), str):
                errors.append("S1 %s.%s must be a string" % (at, k))
        if ad_id is not None:
            ad = tools._ads.get(ad_id)
            if ad is None or ad["ad_source"] != "campaign":
                errors.append("C1 %s: ad_variant_id %s is not a client ad of %s (use the client "
                              "ad you would edit, or null for a new ad)"
                              % (at, ad_id, tools.req["campaign_id"]))
                ad = None
        else:
            ad = None
        if c.get("source_id") and c["source_id"] not in known:
            errors.append("R1 %s: source_id %s is not a record this case can see at as_of %s"
                          % (at, c["source_id"], tools.as_of))
        element = (c.get("element") or "").lower()
        if ad is not None:
            if not ad["ad_copy"] and any(w in element for w in COPY_WORDS):
                errors.append("C2 %s: %s has no ad copy, so its %r cannot be kept or edited"
                              % (at, ad_id, c.get("element")))
            if not ad["cta"] and any(w in element for w in CTA_WORDS):
                errors.append("C2 %s: %s has no CTA" % (at, ad_id))
            if not ad["media_files"] and any(w in element for w in MEDIA_WORDS):
                errors.append("C2 %s: %s has no image or video" % (at, ad_id))
        ref = c.get("reference") or ""
        for m in _TS_RANGE.finditer(ref):
            start = int(round((int(m.group(1)) * 60 + float(m.group(2))) * 1000))
            end = int(round((int(m.group(3)) * 60 + float(m.group(4))) * 1000))
            pool = segments(tools, ad_id) if ad_id else [
                s for a in tools._ads for s in segments(tools, a)]
            starts = {s["segment_start_ms"] for s in pool}
            ends = {s["segment_end_ms"] for s in pool}
            near = lambda x, xs: any(abs(x - y) <= C3_TOLERANCE_MS for y in xs)
            if not (near(start, starts) and near(end, ends) and start < end):
                errors.append("C3 %s: timestamp %s is not on visible video segment bounds of %s "
                              "(starts %s, ends %s; ms)"
                              % (at, m.group(0), ad_id or "the campaign's ads",
                                 sorted(starts), sorted(ends)))
        if ref and not _TS_RANGE.search(ref):
            pool_ads = [tools._ads[ad_id]] if ad else list(tools._ads.values())
            copies = [_norm(a["ad_copy"]) + " " + _norm(a["cta"]) for a in pool_ads]
            for q in _QUOTED.findall(ref):
                if not any(_norm(q).rstrip(".") in t for t in copies):
                    errors.append("C4 %s: quoted %r is not in the copy or CTA of %s"
                                  % (at, q, ad_id or "any campaign ad"))
        for k in ("element", "proposed_change", "reason"):
            texts.append(("%s.%s" % (at, k), c.get(k) or ""))
        texts.append(("%s.reference" % at, _TS_RANGE.sub(" ", ref)))

    # comparisons: text only, mapped onto the code's rows
    analyzed = {a["comparison_id"]: a for a in plan["comparison_basis"]["analyzed"]}
    has_proposed = any(r["status"] == "proposed" for r in plan["comparisons"])
    sec_limit = tools.req["secondary_limit_pct"]
    for i, c in enumerate(draft["comparisons"]):
        at = "comparisons[%d]" % i
        if not isinstance(c, dict):
            errors.append("S1 %s must be an object" % at)
            continue
        for k in ("arms", "varied", "held_fixed"):
            v = c.get(k)
            if v is not None and (not isinstance(v, list) or not all(isinstance(x, str) for x in v)):
                errors.append("S1 %s.%s must be a list of strings" % (at, k))
        status, cid = c.get("status"), c.get("comparison_id")
        if status == "analyzed":
            if cid not in analyzed:
                errors.append("K1 %s: %s is not a comparison visible at as_of; analyzed IDs: %s"
                              % (at, cid, sorted(analyzed) or "none"))
            elif isinstance(c.get("varied"), list) and \
                    len(c["varied"]) < analyzed[cid]["elements_changed"]:
                errors.append("K2 %s: %s changed %d elements; list each one in varied, and credit "
                              "no single element" % (at, cid, analyzed[cid]["elements_changed"]))
        elif status == "proposed":
            if not has_proposed:
                errors.append("K1 %s: the code proposes no test for this question (D13); "
                              "put what to test in the rationale instead" % at)
            rule = c.get("decision_rule")
            if rule is not None:
                if not isinstance(rule, str):
                    errors.append("S1 %s.decision_rule must be a string" % at)
                elif not any(abs(x - float(sec_limit)) < 1e-9 for x in numbers_in(rule)):
                    errors.append("K3 %s: decision_rule must name the secondary limit (%s %s%%)"
                                  % (at, tools.req["secondary_operator"], _fmt(sec_limit)))
        else:
            errors.append("K1 %s: status must be analyzed or proposed" % at)
        for k in ("finding", "decision_rule"):
            if isinstance(c.get(k), str):
                texts.append(("%s.%s" % (at, k), c[k]))
        for k in ("arms", "varied", "held_fixed"):
            if isinstance(c.get(k), list):
                texts.append(("%s.%s" % (at, k), " | ".join(x for x in c[k] if isinstance(x, str))))

    # evidence refs
    for i, e in enumerate(draft["evidence_refs"]):
        at = "evidence_refs[%d]" % i
        if not isinstance(e, dict) or not isinstance(e.get("source_id"), str) \
                or not isinstance(e.get("detail"), str):
            errors.append("S1 %s needs source_id and detail strings" % at)
            continue
        if e["source_id"] not in known:
            errors.append("R1 %s: source_id %s is not a record this case can see at as_of %s"
                          % (at, e["source_id"], tools.as_of))
        texts.append(("%s.detail" % at, e["detail"]))

    # rationale
    rationale = draft["rationale"]
    if not rationale.strip():
        errors.append("S1 rationale is empty")
    sentence = plan.get("rationale_sentence")
    if sentence and _norm(sentence) not in _norm(rationale):
        errors.append("T1 rationale must include this sentence word for word: %s" % sentence)
    missing = plan.get("missing_value_sentence")  # S11: a question-given value not applied
    if missing and _norm(missing) not in _norm(rationale):
        errors.append("T4 rationale must include this sentence word for word: %s" % missing)
    for b in plan.get("blocks") or []:  # D19: the text must match the one booked block
        if b["chosen"] and not (re.search(r"\b%s\b" % re.escape(b["ad_variant_id"]), rationale)
                                and re.search(r"\$\s?%s(?!\d|\.\d)" % re.escape(_fmt(b["block_usd"])),
                                              rationale)):
            errors.append("T5 rationale must name the one complete block booked: %s $%s in %s "
                          "(projected %s); the other blocks get $0"
                          % (b["ad_variant_id"], _fmt(b["block_usd"]), b["scope_id"],
                             b["projected_count"]))
    pending = any(r["primary"]["status"] == "pending" or r["secondary"]["status"] == "pending"
                  for r in plan["decision_metrics"])
    if (plan["unallocated_budget_usd"] or pending) and not _CHANGE.search(rationale):
        errors.append("T2 rationale must say what would change the plan (%s); e.g. a sentence "
                      "with 'would change the plan' or 'revisit ... once it settles'"
                      % ("$%s unallocated" % _fmt(plan["unallocated_budget_usd"])
                         if plan["unallocated_budget_usd"] else "a result is pending"))
    n_sent = len([s for s in re.split(r"(?<=[.!?])\s+", rationale.strip()) if s])
    if len(rationale) > MAX_RATIONALE_CHARS or n_sent > MAX_RATIONALE_SENTENCES:
        errors.append("T3 rationale is %d characters and %d sentences; keep it to at most %d "
                      "sentences and %d characters" % (len(rationale), n_sent,
                                                       MAX_RATIONALE_SENTENCES, MAX_RATIONALE_CHARS))
    texts.append(("rationale", rationale))

    # R1 and R2 over every text field
    for where, text in texts:
        for rid in sorted(set(ID_RE.findall(text))):
            if rid not in known:
                errors.append("R1 %s: %s is not a record this case can see at as_of %s"
                              % (where, rid, tools.as_of))
        bad = ungrounded(text, allowed)
        if bad:
            errors.append("R2 %s: number(s) %s match no computed or record value; copy numbers "
                          "from compute_plan or the tool results" % (where, ", ".join(bad)))
    return errors


def _fmt(x):
    # type: (Optional[float]) -> str
    if x is None:
        return "null"
    return ("%d" % x) if float(x).is_integer() else ("%.2f" % x)
