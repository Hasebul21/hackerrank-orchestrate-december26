"""Analyzed and proposed comparisons (plan.md B6, DECISIONS.md D13).

Code owns every number here; the runtime model (B7) may rewrite the words
(`finding`, `arms` names, `varied`, `held_fixed`) but not the values.

- Analyzed: one row per ab_tests comparison visible at as_of on the case's
  deliveries (Tools.get_ab_tests). Each arm's deliveries are pooled when they are
  the same ad in the same scope (N8). Primary, secondary, pending and meets_limit
  use the B4 rules (metrics.py), so an arm reads exactly like a decision row.
  `varied` lists every change sentence (T14): ab-test_32 changed cup composition
  AND flavor, ab-test_249 changed the presentation AND (per the handoff) the CTA.
- Proposed (D13, S09): only when the question asks for a test. It is written even
  when it does not fit (fits_budget false); it never changes the allocation or
  unallocated_budget_usd (problem_statement.md). Cost and timing come from
  question facts with verbatim quotes (N9, T15), computed in test_feasibility().
- When the question does not ask, but a pending result could still change the
  plan, evidence_gap() writes one rationale sentence saying what to test (D13).
"""
import datetime
import math
import re
from fractions import Fraction
from typing import Dict, List, Optional

import allocate
import metrics

# ---- when does the question ask for a test? (D13) ---------------------------------
# Fallback for the code-only run; in B7 the model records a `test_requested` fact.
# Not a request: "stress-test" (case_08), "test mode"/"test-mode" (case_24),
# "test whether" (case_28, a recount). Dev check: 28/28 agree with the samples.
_TEST_WORD = re.compile(r"(?<![\w-])(tests?|testable|experiments?|follow-up|A/B)(?![\w-])", re.I)
_NOT_A_TEST = re.compile(r"^(tests? (mode|whether)\b)", re.I)


def asks_for_test(question, facts=None):
    # type: (str, Optional[List[Dict]]) -> bool
    for f in facts or []:
        if f.get("kind") == "test_requested":
            return bool(f.get("value"))
    text = question or ""
    for m in _TEST_WORD.finditer(text):
        if not _NOT_A_TEST.match(text[m.start():]):
            return True
    return False


# ---- small helpers --------------------------------------------------------------

def _money(x):
    # type: (Fraction) -> object
    """50 -> 50, 17.5 -> 17.5 (exact cents, as allocate.usd)."""
    return allocate.usd(int((Fraction(x) * 100).limit_denominator(1)))


def _pct(x):
    return ("%g" % float(x))


def _date(text):
    return datetime.datetime.strptime(text, "%Y-%m-%d").date()


def _phrase(name):
    return (name or "").replace("_", " ")


_NUMBER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six",
                 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def _mentions_number(quote, number):
    """True if `number` is written in `quote` as digits ($22, 22, 22.50) or a word."""
    n = Fraction(str(number))
    for m in re.finditer(r"\d+(?:\.\d+)?", quote):
        if Fraction(m.group(0)) == n:
            return True
    word = _NUMBER_WORDS.get(int(n)) if n.denominator == 1 else None
    return bool(word and re.search(r"\b%s\b" % word, quote, re.I))


def _mentions_date(quote, iso):
    d = _date(iso)
    month = d.strftime("%B")
    return bool(iso in quote or re.search(r"\b(%s|%s)\.? %d\b" % (month, month[:3], d.day), quote))


# ---- question facts for a test (checked in Tools.record_question_fact) ------------

def check_test_fact(kind, value, quote):
    # type: (str, object, str) -> Optional[str]
    """None if the fact is well formed and every number in it is written in the
    quote; else the error. The quote itself is checked verbatim by tools.py."""
    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0

    def whole(v):
        return isinstance(v, int) and not isinstance(v, bool) and v >= 0

    if kind == "test_requested":
        return None if isinstance(value, bool) else "test_requested value must be true or false"
    if kind == "test_price":
        if not (isinstance(value, dict) and num(value.get("per_arm_usd"))
                and whole(value.get("arms", 2)) and value.get("arms", 2) >= 2
                and num(value.get("one_time_usd", 0))
                and set(value) <= {"per_arm_usd", "arms", "one_time_usd"}):
            return ("test_price value must be {per_arm_usd, arms (default 2), "
                    "one_time_usd (default 0)}")
        for k in ("per_arm_usd", "one_time_usd"):
            if value.get(k) and not _mentions_number(quote, value[k]):
                return "%s %s is not written in the quote" % (k, value[k])
        return None
    if kind == "test_date":
        keys = {"start_on", "sample_per_arm", "per_day_per_arm", "review_days"}
        if not (isinstance(value, dict) and keys <= set(value)
                and set(value) <= keys | {"available_per_arm"}):
            return ("test_date value must be {start_on, sample_per_arm, per_day_per_arm, "
                    "review_days, available_per_arm (optional)}")
        try:
            _date(value["start_on"])
        except (TypeError, ValueError):
            return "start_on must be YYYY-MM-DD"
        for k in ("sample_per_arm", "per_day_per_arm", "review_days", "available_per_arm"):
            if k in value and not whole(value[k]):
                return "%s must be a non-negative integer" % k
        if value["per_day_per_arm"] == 0:
            return "per_day_per_arm must be above 0"
        if not _mentions_date(quote, value["start_on"]):
            return "start_on %s is not written in the quote" % value["start_on"]
        for k in ("sample_per_arm", "per_day_per_arm", "review_days", "available_per_arm"):
            if k in value and not _mentions_number(quote, value[k]):
                return "%s %s is not written in the quote" % (k, value[k])
        return None
    if kind == "test_deadline":
        try:
            _date(value)
        except (TypeError, ValueError):
            return "test_deadline value must be YYYY-MM-DD"
        if not _mentions_date(quote, value):
            return "test_deadline %s is not written in the quote" % value
        return None
    return None


def _fact(facts, kind):
    found = [f for f in facts or [] if f.get("kind") == kind]
    return found[-1] if found else None


# ---- the function to trace: test cost and timing (T15) ---------------------------

def test_feasibility(price, timing, deadline, available_usd):
    # type: (Optional[Dict], Optional[Dict], Optional[str], float) -> Dict
    """Cost and timing of a proposed test, every step kept for the interview.

    price:    test_price fact value  {per_arm_usd, arms, one_time_usd}
    timing:   test_date fact value   {start_on, sample_per_arm, per_day_per_arm,
                                      review_days, available_per_arm}
    deadline: test_deadline fact value (YYYY-MM-DD), the date the result is needed
    available_usd: budget left after the rollout = unallocated_budget_usd

    case_88 (ad-limit_13, $17 left): 2 x $22 + $6 = $50 > $17 -> fits_budget false;
    start 01-28 (day 0) + ceil(15 / 18) = 1 delivery day + 2 review days = 01-31,
    deadline 01-31 -> fits_deadline true.
    """
    out, steps = {}, []
    if price is not None:
        arms = int(price.get("arms", 2))
        per_arm = Fraction(str(price["per_arm_usd"]))
        fees = Fraction(str(price.get("one_time_usd", 0)))
        cost = arms * per_arm + fees                       # both arms + one-time fees
        available = Fraction(str(available_usd))           # rollout first, test from the rest
        out.update(estimated_cost_usd=_money(cost), available_for_test_usd=_money(available),
                   fits_budget=cost <= available)
        steps.append("cost = %d x $%s + $%s = $%s" % (arms, _money(per_arm), _money(fees),
                                                      _money(cost)))
        steps.append("available = budget - rollout = $%s; fits_budget = %s <= %s is %s"
                     % (_money(available), _money(cost), _money(available), out["fits_budget"]))
    result_on, enough = None, True
    if timing is not None:
        sample, per_day = int(timing["sample_per_arm"]), int(timing["per_day_per_arm"])
        delivery_days = -(-sample // per_day)              # ceil: a part day is a full day
        review_days = int(timing["review_days"])
        start = _date(timing["start_on"])                  # the start date is day 0
        result_on = start + datetime.timedelta(days=delivery_days + review_days)
        cap = timing.get("available_per_arm")
        enough = cap is None or sample <= int(cap)
        out.update(sample_per_arm=sample, delivery_days=delivery_days, review_days=review_days,
                   result_on=result_on.isoformat())
        steps.append("delivery days = ceil(%d / %d) = %d" % (sample, per_day, delivery_days))
        steps.append("result = %s + %d + %d days = %s" % (start.isoformat(), delivery_days,
                                                          review_days, result_on.isoformat()))
        if cap is not None:
            steps.append("sample %d per arm <= %s available per arm is %s" % (sample, cap, enough))
    if deadline is not None:
        # fits_deadline only when the request gives a date for the result (output_json.md)
        if result_on is None:
            out["fits_deadline"] = None
            steps.append("deadline %s given but no timing terms: fits_deadline null" % deadline)
        else:
            out["fits_deadline"] = result_on <= _date(deadline) and enough
            steps.append("fits_deadline = %s <= %s%s is %s"
                         % (result_on.isoformat(), deadline,
                            " and enough recipients" if timing.get("available_per_arm") is not None
                            else "", out["fits_deadline"]))
    return {"fields": out, "steps": steps}


# ---- analyzed comparisons ---------------------------------------------------------

_TEMPLATE = re.compile(r"^(This is the |The caption opens |The button reads |The ad has no CTA"
                       r"|Arm B contains the change|Use the .* to verify|The incumbent retains)")
_BOTH = re.compile(r"^(.*?) changed in both (.+?) and (.+?)\.?$")


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.”])\s+(?=[A-Z“])", text or "") if s.strip()]


def change_elements(arms):
    # type: (List[Dict]) -> List[str]
    """Every change sentence of the comparison, deduplicated (T14). A sentence
    "X changed in both A and B" counts as two elements (ab-test_32)."""
    out = []
    for arm in arms:
        for s in _sentences(arm.get("changed_element")):
            if _TEMPLATE.match(s):
                continue
            m = _BOTH.match(s)
            items = ["%s: %s" % (m.group(1), m.group(2)), "%s: %s" % (m.group(1), m.group(3))] \
                if m else [s.rstrip(".")]
            for item in items:
                if item not in out:
                    out.append(item)
    return out


_HELD_PREFIX = re.compile(r"^(Both arms shared|Design controls and observed settings:|"
                          r"Across the arms, the test kept|.*the matched conditions were|Same)\s*", re.I)


def held_fixed_items(arms):
    # type: (List[Dict]) -> List[str]
    """Items held fixed, from the first sentence of the design note (5 templates
    in ab_tests) plus any "X held fixed." sentence. The model may reword them."""
    out = []
    for arm in arms:
        for s in _sentences(arm.get("held_fixed")):
            if re.search(r" ran on .* on \d{4}-", s):
                continue
            body = s.rstrip(".")
            if body.lower().endswith("held fixed"):
                body = body[:-len("held fixed")]
            elif _HELD_PREFIX.match(body):
                body = _HELD_PREFIX.sub("", body)
            else:
                continue
            for part in re.split(r",\s*(?:and\s+)?|\s+and\s+", body):
                part = part.strip()
                if part and part not in out:
                    out.append(part)
    return out


def pool_arm(arm, perf_by_id, request, test_scopes=None):
    # type: (Dict, Dict[str, Dict], Dict, Optional[set]) -> Dict
    """One arm -> its pooled result (N8), read exactly like a decision row.

    case_01 ab-test_01 arm_01 = delivery_01 (ad_13, Boston): $72 / 12 = $6.00,
    3/25 = 12% > 10% -> meets_limit false. Deliveries are pooled only when they are
    the same ad in the same scope. test_scopes: the scope(s) the other arms ran in;
    a delivery outside them is left out and listed (case_52 ab-test_52 arm_02:
    delivery_623 ran in scope_193, "Open prospecting outside the assigned
    eligibility cohort", so only delivery_622 in scope_191 is compared).
    """
    dels = [perf_by_id[d] for d in arm["delivery_ids"] if d in perf_by_id]
    excluded = []
    if test_scopes and len({d["scope_id"] for d in dels}) > 1:
        keep = [d for d in dels if d["scope_id"] in test_scopes]
        if keep:
            excluded = [{"delivery_id": d["delivery_id"], "scope_id": d["scope_id"],
                         "audience": d.get("audience"),
                         "reason": "outside the audience the other arm ran in"}
                        for d in dels if d["scope_id"] not in test_scopes]
            dels = keep
    base = {"arm_id": arm["arm_id"], "delivery_ids": [d["delivery_id"] for d in dels]
            if excluded else list(arm["delivery_ids"]),
            "excluded": excluded,
            "ad_ids": sorted({d["ad_id"] for d in dels}),
            "scope_ids": sorted({d["scope_id"] for d in dels})}
    if not dels or len(dels) + len(excluded) < len(arm["delivery_ids"]):
        base.update(pooled=False, reason="a delivery of this arm is not visible at as_of",
                    primary=None, secondary=None, spend_usd=None, qualifying_outcomes=None,
                    refs=list(arm["delivery_ids"]))
        return base
    if len(base["ad_ids"]) > 1 or len(base["scope_ids"]) > 1:
        base.update(pooled=False, reason="deliveries of different ads or scopes: not pooled",
                    primary=None, secondary=None, spend_usd=None, qualifying_outcomes=None,
                    refs=list(arm["delivery_ids"]))
        return base
    pooled = metrics.pool(dels)
    pooled.update(ad_id=base["ad_ids"][0], scope_id=base["scope_ids"][0])
    primary, _ = metrics.primary_metric(request, pooled)
    secondary, _ = metrics.secondary_metric(request, pooled)
    base.update(pooled=len(dels) > 1, primary=primary, secondary=secondary,
                spend_usd=metrics._num(pooled["spend_usd"]),
                qualifying_outcomes=pooled["outcomes"],
                refs=pooled["delivery_ids"] + pooled["primary_report_ids"]
                + pooled["secondary_report_ids"])
    return base


def _arm_text(r, request, plan_usd):
    where = "%s, %s" % (", ".join(r["ad_ids"]) or "no visible ad", "+".join(r["delivery_ids"]))
    if r["primary"] is None:
        return "%s (%s): %s." % (r["arm_id"], where, r["reason"])
    p, s = r["primary"], r["secondary"]
    event = _phrase(request["success_event"])
    if p["value"] is None:
        prim = "primary %s" % p["status"]
    elif p["name"] == "cost_per_outcome":
        prim = "$%.2f per %s ($%s spend, %s outcomes)" % (p["value"], event, _money(Fraction(
            str(r["spend_usd"]))), r["qualifying_outcomes"])
    elif p["name"] == "net_value":
        prim = "net value $%.2f ($%s spend, %s outcomes)" % (p["value"], _money(Fraction(
            str(r["spend_usd"]))), r["qualifying_outcomes"])
    else:
        prim = "%s confirmed %s" % (p["value"], event)
    sec_name = _phrase(s["name"])
    if s["status"] == "pending":
        sec = "%s pending at as_of, so it cannot be funded yet" % sec_name
    elif s["value"] is None:
        sec = "%s unavailable" % sec_name
    else:
        sec = "%s %s%% (%s/%s) %s the %s %s%% limit" % (
            sec_name, _pct(s["value"]), s.get("numerator"), s.get("denominator"),
            "meets" if s["meets_limit"] else "misses", s["operator"], _pct(s["limit"]))
    money = plan_usd.get((r["ad_ids"][0], r["scope_ids"][0]), 0)
    text = "%s (%s): %s; %s; today's plan books $%s for it." % (r["arm_id"], where, prim, sec,
                                                                  money)
    for x in r.get("excluded", []):
        text += (" %s (%s) is left out: it ran outside the audience the other arm ran in."
                 % (x["delivery_id"], x["scope_id"]))
    return text


def analyze(ab_tests, performance, request, plan):
    # type: (Dict, Dict, Dict, Dict) -> List[Dict]
    """Every visible comparison -> {"row": analyzed output object, "arms": pooled
    arm results, "elements": n changed, "refs": record IDs}."""
    perf = {d["delivery_id"]: d for d in performance["deliveries"]}
    plan_usd = {(a["ad_variant_id"], a["scope"]["scope_id"]): a["allocation_usd"]
                for a in plan["allocations"]}
    out = []
    for t in ab_tests["comparisons"]:
        arms = []
        for a in t["arms"]:
            others = {perf[d]["scope_id"] for b in t["arms"] if b is not a
                      for d in b["delivery_ids"] if d in perf}
            arms.append(pool_arm(a, perf, request, others))
        varied = change_elements(t["arms"])
        held = held_fixed_items(t["arms"])
        credit = ("Only one element changed, so the difference can be credited to it."
                  if len(varied) == 1 else
                  "%d elements changed together, so no single element gets the credit; "
                  "compare the full ads." % len(varied))
        finding = " ".join([_arm_text(r, request, plan_usd) for r in arms] + [credit])
        row = {"status": "analyzed", "comparison_id": t["comparison_id"],
               "arms": [a["arm_id"] for a in t["arms"]], "varied": varied,
               "held_fixed": held, "finding": finding}
        refs = [t["comparison_id"]] + [x for r in arms for x in r["refs"]]
        out.append({"row": row, "arms": arms, "elements": len(varied), "refs": refs})
    return out


# ---- proposed comparison (D13) ----------------------------------------------------

def decision_rule(request):
    # type: (Dict) -> str
    """Names the primary result and the secondary limit that would make the client
    switch (plan.md B6), e.g. case_01: "... and seven day uninstall rate stays at
    or below 10% after both arms settle."""
    event = _phrase(request["success_event"])
    primary = {"cost_per_outcome": "lowers cost per %s" % event,
               "net_value": "raises net value per dollar from %s" % event,
               "max_confirmed_outcomes": "brings more confirmed %s" % event}[request["objective"]]
    op = {"<=": "at or below", "<": "below", ">=": "at or above", ">": "above"}[
        request["secondary_operator"]]
    return ("Switch if the edited arm %s and %s stays %s %s%% after both arms settle; "
            "otherwise keep the current ad." % (primary, _phrase(request["secondary_metric"]), op,
                                                _pct(request["secondary_limit_pct"])))


def propose(request, facts, plan, scopes):
    # type: (Dict, List[Dict], Dict, List[Dict]) -> Optional[Dict]
    """The proposed test when the question asks for one (D13), else None.

    Base ad = the first ad booked (or the best-ranked one). The words for arms,
    varied and held_fixed are a code fallback; the model writes them in B7.
    """
    if not asks_for_test(request["question"], facts):
        return None
    first = (plan["allocations"][:1] or [{"ad_variant_id": r["ad_variant_id"],
                                          "scope": {"scope_id": r["scope_id"]}}
                                         for r in plan.get("ranking", [])[:1]] or [None])[0]
    ad = first["ad_variant_id"] if first else None
    region = None
    if first:
        region = next((s["region"] for s in scopes if s["scope_id"] == first["scope"]["scope_id"]),
                      None)
    row = {"status": "proposed", "comparison_id": None,
           "arms": ["current %s" % (ad or "ad"), "%s with the tested change" % (ad or "ad")],
           "varied": ["the creative element the question asks to test"],
           "held_fixed": [x for x in ["%s audience" % region if region else "audience",
                                      "placement", "offer", "dates", "spend per arm"]]}
    price, timing = _fact(facts, "test_price"), _fact(facts, "test_date")
    deadline = _fact(facts, "test_deadline")
    feas = test_feasibility(price and price["value"], timing and timing["value"],
                            deadline and deadline["value"], plan["unallocated_budget_usd"])
    row.update(feas["fields"])
    row["decision_rule"] = decision_rule(request)
    refs = []
    for f in (price, timing, deadline):
        if f and f["found_in"] != "question" and f["found_in"] not in refs:
            refs.append(f["found_in"])
    return {"row": row, "steps": feas["steps"], "refs": refs, "base": first}


# ---- D13 addition: one rationale sentence when the question does not ask -----------

def evidence_gap(request, rows, plan, scopes, limits, analyses=()):
    # type: (Dict, List[Dict], Dict, List[Dict], List[Dict], List[Dict]) -> Optional[str]
    """One sentence on what to test, or None. Only when the question does not ask
    for a test (D13). A pending ad can change the plan when its scope still has
    room and money is left, or when its primary is pending or beats an ad funded
    in that scope. case_01 Seattle ad_12 ($10 vs ad_13 $6, scope full): None.
    """
    funded = {}  # scope -> list of (efficiency, usd)
    by_row = {(r["row"]["ad_variant_id"], r["row"]["scope"]["scope_id"]): r["row"] for r in rows}
    for a in plan["allocations"]:
        key = (a["ad_variant_id"], a["scope"]["scope_id"])
        eff = None
        if key in by_row and request.get("incentive_cost_usd") is None:
            eff = allocate.efficiency(by_row[key], request)
        funded.setdefault(key[1], []).append((eff, a["allocation_usd"]))
    caps = {s["scope_id"]: s["max_spend_usd"] for s in scopes if s["eligible"]}
    blocked = {(l["scope_id"], l["ad_id"]) for l in limits or []
               if l["max_spend_usd"] == 0 or l["remaining_capacity"] == 0}
    money_left = allocate.cents(plan["unallocated_budget_usd"]) > 0
    for item in rows:
        row = item["row"]
        ad, scope = row["ad_variant_id"], row["scope"]["scope_id"]
        p, s = row["primary"], row["secondary"]
        if (ad, scope) in blocked or scope not in caps:
            continue
        if p["status"] != "pending" and s["status"] != "pending":
            continue
        spent = sum(usd for _, usd in funded.get(scope, []))
        room = caps[scope] is None or spent < caps[scope]
        could = money_left and room
        if p["status"] == "pending":
            could = could or bool(funded.get(scope))
        elif (p["value"] is not None and row["qualifying_outcomes"]
              and request.get("incentive_cost_usd") is None):
            mine = allocate.efficiency(row, request)
            could = could or any(e is not None and mine > e for e, _ in funded.get(scope, []))
        if not could:
            continue
        what = "primary result" if p["status"] == "pending" else _phrase(s["name"])
        settles = (item["basis"]["primary"].get("pending_settles_on") if p["status"] == "pending"
                   else item["basis"]["secondary"].get("pending_settles_on"))
        # An ad funded in this scope -> compare against it; none funded -> just revisit
        # (case_13: ad_56, nothing booked, $200 unallocated).
        if any(usd for _, usd in funded.get(scope, [])):
            action = "test it against the funded ad once it settles and switch"
        else:
            action = "revisit it once it settles and fund it"
        return ("More evidence could change this plan: %s in %s has its %s pending%s, so %s "
                "only if it meets the %s %s%% limit."
                % (ad, scope, what, " until %s" % settles if settles else "", action,
                   s["operator"], _pct(s["limit"])))
    for a in analyses:
        if a["elements"] > 1:
            return ("More evidence could change this plan: %s changed %d elements at once, so a "
                    "test that changes only one would show which drove the result."
                    % (a["row"]["comparison_id"], a["elements"]))
    return None


def comparisons(request, facts, ab_tests, performance, rows, plan, scopes, limits):
    # type: (Dict, List[Dict], Dict, Dict, List[Dict], Dict, List[Dict], List[Dict]) -> Dict
    """The whole B6 step for one case: comparisons_json rows plus their basis."""
    analyses = analyze(ab_tests, performance, request, plan)
    proposed = propose(request, facts, plan, scopes)
    gap = None if proposed else evidence_gap(request, rows, plan, scopes, limits, analyses)
    out_rows = [a["row"] for a in analyses] + ([proposed["row"]] if proposed else [])
    return {"rows": out_rows, "analyzed": analyses, "proposed": proposed,
            "test_requested": asks_for_test(request["question"], facts),
            "rationale_sentence": gap}
