"""Allocation: which ads get money, in which scope, and how much (plan.md B5).

Input is metrics.decision_rows(), so every metric is already as_of-filtered,
pooled and checked against the secondary limit. This module never reads the
database.

Rules in one place:
- Pass (D4, D12): eligible scope, primary confirmed or projected, meets_limit
  true. Pending, unavailable or failing rows are never funded. Question facts
  can remove more ads: min_outcomes (case_43 "at least 9") and
  required_wording (case_326 / case_599).
- Value guard ("money without evidence stays unspent", plan.md §0): net_value
  must be > 0, max_confirmed_outcomes must have at least 1 outcome.
- Rank (D12): lowest cost per outcome; highest net value per dollar of past
  spend (D1 step 2); most outcomes per dollar. Compared as exact fractions.
  Exact ties: lower secondary rate (higher for `>=`), more outcomes, lower ad_id
  (D3), then lower scope_id so the order is always the same.
- Fill (D12): in rank order, each pair gets
  min(scope cap left, ad limit in force, budget left). When the best ad stops at
  its ad limit, the next passing ad fills the rest of that scope (case_26).
  A NULL scope cap means no scope cap (N5); a $0 limit or 0 remaining capacity
  blocks the ad (T5c). The base is the request's budget_usd (T19).
- Incentive reservation (D6): at most one booking, the best ad whose secondary
  is settled (confirmed) and passes.
- Indivisible blocks (D19): an in-force ad limit whose reason says "indivisible"
  is all or nothing: the ad gets exactly max_spend_usd or $0, never part of it.
  When the question says "at most one complete block", only one such block may be
  booked: the one with the highest projected count (block / historical spend x
  outcomes, rounded down), D3 order on ties. case_54: ad_41 $150 projects 11,
  ad_42 $71 projects 7, so ad_41 $150 and $10 unallocated.
Money is counted in integer cents, so sums never drift.
"""
import math
import re
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

ONE_BLOCK = re.compile(r"\bat most one complete block\b", re.I)  # D19, the 10 block questions


# ---- money --------------------------------------------------------------------

def cents(usd):
    # type: (float) -> int
    return int((Fraction(str(usd)) * 100).limit_denominator(1))


def usd(c):
    # type: (int) -> object
    """55 stays 55 (the samples write whole dollars as integers), 12.5 stays 12.5."""
    return c // 100 if c % 100 == 0 else c / 100.0


def _num_id(x):
    # "ad_58" -> 58, so ad_9 sorts before ad_10
    try:
        return int(str(x).rsplit("_", 1)[1])
    except (IndexError, ValueError):
        return 0


# ---- indivisible blocks (D19) -----------------------------------------------------

def indivisible(limit):
    # type: (Optional[Dict]) -> bool
    """The limit is a signed block booked whole or not at all (its reason says so)."""
    return bool(limit) and "indivisible" in (limit.get("reason") or "").lower()


def one_block_question(request):
    # type: (Dict) -> bool
    return bool(ONE_BLOCK.search(request.get("question") or ""))


def projected_count(block_usd, spend_usd, outcomes):
    # type: (float, float, Optional[int]) -> Optional[int]
    """The question's own rule: quoted budget / historical spend x outcomes of that
    delivery, rounded down. case_54 ad_41: 150 / 1453.08 x 108 = 11.15 -> 11."""
    if outcomes is None or not spend_usd:
        return None
    return int(math.floor(Fraction(str(block_usd)) / Fraction(str(spend_usd)) * outcomes))


# ---- question filters -----------------------------------------------------------

def _applies(fact, ad_id, scope_id):
    return fact.get("ad_id") in (None, ad_id) and fact.get("scope_id") in (None, scope_id)


def question_filter(ad_id, scope_id, outcomes, facts):
    # type: (str, str, Optional[int], List[Dict]) -> Optional[str]
    """Reason this ad is removed by a question fact, or None if it may be funded.

    min_outcomes: value = the minimum count (case_43 "at least 9").
    required_wording (S11, the user's rule): only a fact with applies_to "rollout"
    (the question makes the wording a condition for funding today's booking) and
    value false removes an ad, and only that ad in that fact's scope (every scope
    when the fact names none). A fact for a future test (applies_to "test") or a
    true fact never removes anything. case_599: ad_61 false for the rollout -> removed;
    case_50: the wording is for the New York test -> no ad removed.
    """
    for f in facts or []:
        if f.get("kind") == "min_outcomes" and _applies(f, ad_id, scope_id):
            need = int(f["value"])
            if outcomes is None or outcomes < need:
                return "fewer than %d qualifying outcomes (question: %s)" % (need, f["quote"])
    for f in facts or []:
        if (f.get("kind") == "required_wording" and f.get("applies_to") == "rollout"
                and f.get("value") is False and f.get("ad_id") == ad_id
                and f.get("scope_id") in (None, scope_id)):
            return "copy lacks the wording the rollout requires (question: %s)" % f["quote"]
    return None


# ---- candidates -----------------------------------------------------------------

def _secondary_counts(item):
    """Counts behind the secondary rate. They sit in the row when the question
    asks for counts (D11), else in the basis; for a question bound they are
    already the worst case (N11)."""
    sec, basis = item["row"]["secondary"], item["basis"]["secondary"]
    return (sec.get("numerator", basis.get("numerator")),
            sec.get("denominator", basis.get("denominator")))


def efficiency(row, request, reserve_usd=None):
    # type: (Dict, Dict, Optional[float]) -> Fraction
    """Higher is better. cost_per_outcome: outcomes per dollar (= lowest cost);
    net_value: net per dollar of past spend (D1), or per reserved dollar (D6);
    max_confirmed_outcomes: outcomes per dollar."""
    spend = Fraction(str(row["spend_usd"]))
    n = row["qualifying_outcomes"]
    objective = request["objective"]
    if objective == "net_value":
        base = Fraction(str(reserve_usd)) if reserve_usd else spend
        return Fraction(str(row["primary"]["value"])) / base
    return Fraction(n) / spend


def candidates(rows, request, facts=None, limits=None):
    # type: (List[Dict], Dict, Optional[List[Dict]], Optional[List[Dict]]) -> Tuple[List[Dict], List[Dict]]
    """Split decision rows into passing candidates and dropped rows with a reason.

    rows: metrics.decision_rows(); limits: Tools.get_limits()["limits"].
    """
    by_key = {(l["scope_id"], l["ad_id"]): l for l in limits or []}
    incentive = request.get("incentive_cost_usd") is not None
    passing, dropped = [], []
    for item in rows:
        row = item["row"]
        ad_id, scope_id = row["ad_variant_id"], row["scope"]["scope_id"]
        prim, sec = row["primary"], row["secondary"]
        limit = by_key.get((scope_id, ad_id))
        reason = None
        if prim["status"] not in ("confirmed", "projected") or prim["value"] is None:
            reason = "primary %s" % prim["status"]
        elif sec["meets_limit"] is None:
            reason = "secondary %s" % sec["status"]
        elif sec["meets_limit"] is False:
            reason = "secondary %s %s %s fails" % (sec["value"], sec["operator"], sec["limit"])
        elif incentive and sec["status"] != "confirmed":
            reason = "incentive reservation needs a settled secondary (D6)"
        elif request["objective"] == "net_value" and prim["value"] <= 0:
            reason = "net value %s is not above 0" % prim["value"]
        elif request["objective"] == "max_confirmed_outcomes" and not prim["value"]:
            reason = "0 qualifying outcomes"
        elif limit is not None and (limit["max_spend_usd"] == 0 or limit["remaining_capacity"] == 0):
            reason = "blocked by %s ($%s, capacity %s)" % (
                limit["limit_id"], limit["max_spend_usd"], limit["remaining_capacity"])
        else:
            reason = question_filter(ad_id, scope_id, row["qualifying_outcomes"], facts)
        if reason:
            dropped.append({"ad_variant_id": ad_id, "scope_id": scope_id, "reason": reason})
            continue
        num, den = _secondary_counts(item)
        reserve = limit["max_spend_usd"] if (incentive and limit) else None
        passing.append({"ad_variant_id": ad_id, "scope_id": scope_id,
                        "efficiency": efficiency(row, request, reserve),
                        "secondary_rate": Fraction(num, den) if den else None,
                        "outcomes": row["qualifying_outcomes"] or 0,
                        "primary_value": prim["value"], "limit": limit,
                        "projected_block": projected_count(
                            limit["max_spend_usd"], row["spend_usd"], row["qualifying_outcomes"])
                        if indivisible(limit) else None,
                        "spend_usd": row["spend_usd"]})
    return passing, dropped


def rank_key(c, operator):
    """Sort key, best first (D12 efficiency, then the D3 tie rule)."""
    rate = c["secondary_rate"] if c["secondary_rate"] is not None else Fraction(0)
    rate_key = rate if operator in ("<=", "<") else -rate
    return (-c["efficiency"], rate_key, -c["outcomes"], _num_id(c["ad_variant_id"]),
            _num_id(c["scope_id"]))


# ---- the function to trace ------------------------------------------------------

def book(ranked, scope_room, budget_usd, single=False):
    # type: (List[Dict], Dict[str, Optional[float]], float, bool) -> Dict
    """Fill the ranked candidates in order (D12).

    ranked: passing candidates, best first; each has ad_variant_id, scope_id and
    `limit` (the in-force ad limit or None). scope_room: scope_id -> scope cap
    (None = no cap, N5). single: book at most one (incentive reservation, D6).

    Each booking gets min(scope cap left, ad limit, budget left) and records
    which of the three stopped it. case_26: ad_120 Florida stops at $25
    (ad-limit_06), ad_120 California at $87 (scope cap), ad_117 Florida takes
    the $50 left under the Florida $105 cap; budget left 0.
    An indivisible limit (D19) gets exactly its amount when budget and scope cap
    have room for all of it, else $0.
    """
    left = cents(budget_usd)
    scope_left = {s: (None if cap is None else cents(cap)) for s, cap in scope_room.items()}
    allocations, steps = [], []
    for c in ranked:
        ad_id, scope_id, limit = c["ad_variant_id"], c["scope_id"], c["limit"]
        caps = [(left, "budget")]
        if scope_left.get(scope_id) is not None:
            caps.append((scope_left[scope_id], "scope cap %s" % scope_id))
        if indivisible(limit):
            block = cents(limit["max_spend_usd"])
            room, short = min(caps, key=lambda x: x[0])
            if room < block:
                steps.append({"ad_variant_id": ad_id, "scope_id": scope_id, "usd": 0,
                              "stopped_by": "indivisible block %s $%s does not fit the %s left"
                                            % (limit["limit_id"], usd(block), short)})
                continue
            caps = [(block, "indivisible block %s" % limit["limit_id"])]
        elif limit is not None:
            caps.append((cents(limit["max_spend_usd"]), "ad limit %s" % limit["limit_id"]))
        amount, stopped_by = min(caps, key=lambda x: x[0])
        if amount <= 0:
            steps.append({"ad_variant_id": ad_id, "scope_id": scope_id, "usd": 0,
                          "stopped_by": stopped_by + " already used"})
            continue
        allocations.append({"ad_variant_id": ad_id, "scope": {"scope_id": scope_id},
                            "allocation_usd": usd(amount)})
        steps.append({"ad_variant_id": ad_id, "scope_id": scope_id, "usd": usd(amount),
                      "stopped_by": stopped_by})
        left -= amount
        if scope_left.get(scope_id) is not None:
            scope_left[scope_id] -= amount
        if single:
            break
    return {"allocations": allocations, "unallocated_budget_usd": usd(left), "steps": steps}


def allocate(rows, request, scopes, limits=None, facts=None):
    # type: (List[Dict], Dict, List[Dict], Optional[List[Dict]], Optional[List[Dict]]) -> Dict
    """The whole B5 step for one case.

    scopes: Dataset.scopes(case_id) (max_spend_usd, eligible). Only eligible
    scopes can be funded (T5a); decision_rows already holds only those.
    """
    passing, dropped = candidates(rows, request, facts, limits)
    eligible = {s["scope_id"] for s in scopes if s["eligible"]}
    for c in [c for c in passing if c["scope_id"] not in eligible]:  # guard, never expected
        passing.remove(c)
        dropped.append({"ad_variant_id": c["ad_variant_id"], "scope_id": c["scope_id"],
                        "reason": "scope not eligible"})
    ranked = sorted(passing, key=lambda c: rank_key(c, request["secondary_operator"]))
    blocks = []  # D19: the one-block choice, for the plan and the rationale
    if one_block_question(request):
        cands = [c for c in ranked if indivisible(c["limit"])]
        order = sorted(cands, key=lambda c: (-(c["projected_block"] if c["projected_block"]
                                                is not None else -1),
                                             rank_key(c, request["secondary_operator"])[1:]))  # D3
        chosen = order[0] if order else None
        for c in order:
            blocks.append({"ad_variant_id": c["ad_variant_id"], "scope_id": c["scope_id"],
                           "limit_id": c["limit"]["limit_id"],
                           "block_usd": c["limit"]["max_spend_usd"],
                           "historical_spend_usd": c["spend_usd"], "outcomes": c["outcomes"],
                           "projected_count": c["projected_block"], "chosen": c is chosen})
            if c is not chosen:
                ranked.remove(c)
                dropped.append({"ad_variant_id": c["ad_variant_id"], "scope_id": c["scope_id"],
                                "reason": "the question allows one complete block; %s projects "
                                          "%s, %s projects %s" % (
                                              chosen["ad_variant_id"], chosen["projected_block"],
                                              c["ad_variant_id"], c["projected_block"])})
        if chosen is not None:  # the chosen block is booked first
            ranked.remove(chosen)
            ranked.insert(0, chosen)
    room = {s["scope_id"]: s["max_spend_usd"] for s in scopes if s["scope_id"] in eligible}
    result = book(ranked, room, request["budget_usd"],
                  single=request.get("incentive_cost_usd") is not None)
    result["ranking"] = [{"ad_variant_id": c["ad_variant_id"], "scope_id": c["scope_id"],
                          "primary_value": c["primary_value"]} for c in ranked]
    result["dropped"] = dropped
    result["blocks"] = blocks
    total = sum(cents(a["allocation_usd"]) for a in result["allocations"])
    assert total + cents(result["unallocated_budget_usd"]) == cents(request["budget_usd"])
    return result
