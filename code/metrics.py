"""decision_metrics rows for all three objectives (plan.md B4).

Input is `Tools.get_performance()`, so every number is already as_of-filtered and
the latest snapshot per delivery (D9). This module never reads the database.

One row per client ad in each eligible scope of the case (this matches all 270
sample rows). Several deliveries of the same ad in one scope are pooled (N8).

Rules in one place:
- Primary (N3): only stage `outcome` rows of the success event, already picked
  by get_performance. cost_per_outcome = spend / outcomes; net_value per D1 or,
  with an incentive, the reservation formula (plan.md §6, N7 floor);
  max_confirmed_outcomes = outcome count (N10).
- Pending (D4, confirmed S07): a result not settled at as_of is never counted:
  value null, status `pending`, meets_limit null. A count reported later is not
  visible here at all. Only a question bound (`secondary_bound` fact) can stand
  in for a pending secondary, on its worst case, status `projected` (N11).
- meets_limit (N6, T9): exact integer compare num*100 vs limit*den, inclusive,
  operator honored.
- Incentive net_value (D6, S07): status `projected`, because it rests on an
  estimate of future orders, not on a settled result.
- The secondary carries numerator/denominator only when the question asks for
  counts (a `report_counts` fact); they stay in the basis either way.
"""
import math
import re
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

UNITS = {"cost_per_outcome": "USD", "net_value": "USD", "max_confirmed_outcomes": "count"}
_CONTRIBUTION = re.compile(r"Contribution is \$(\d+(?:\.\d+)?) per qualifying order")


# ---- small exact helpers ------------------------------------------------------

def _frac(x):
    return Fraction(str(x))


def meets_limit(numerator, denominator, operator, limit_pct):
    # type: (int, int, str, float) -> Optional[bool]
    """Exact, inclusive: case_38 82/1025 = 8% meets <= 8; case_76 ad_23 88.18% meets >= 88."""
    if numerator is None or not denominator:
        return None
    left, right = Fraction(numerator) * 100, _frac(limit_pct) * denominator
    if operator == "<=":
        return left <= right
    if operator == ">=":
        return left >= right
    if operator == "<":
        return left < right
    if operator == ">":
        return left > right
    raise ValueError("unknown operator %r" % operator)


def rate_pct(numerator, denominator):
    if numerator is None or not denominator:
        return None
    return round(100.0 * numerator / denominator, 2)


def tolerance(failures, denominator, operator, limit_pct, unresolved=0):
    # type: (int, int, str, float, int) -> Optional[int]
    """Most additional failures that still meet the limit (case_642: 2, case_643: 1).

    For `<=` the failures are the numerator. For `>=` the numerator counts passes:
    `failures` is then the number of known passes and the answer is how many of the
    `unresolved` may fail. Never below 0.
    """
    if not denominator:
        return None
    cap = _frac(limit_pct) * denominator / 100
    if operator in ("<=", "<"):
        most = math.floor(cap) if operator == "<=" else math.ceil(cap) - 1
        return max(0, most - failures)
    least = math.ceil(cap) if operator == ">=" else math.floor(cap) + 1
    return max(0, failures + unresolved - least)


def _num(x):
    """58.0 stays 58.0, 46.650000001 becomes 46.65."""
    return None if x is None else round(float(x), 2)


# ---- pooling (N8) -------------------------------------------------------------

def pool(deliveries):
    # type: (List[Dict]) -> Dict
    """Add up one ad's deliveries in one scope. Any pending part makes the pool
    pending (D4); any missing part makes it unavailable."""
    spend = sum(d["spend_usd"] or 0 for d in deliveries)
    prim = [d["primary"] for d in deliveries]
    sec = [d["secondary"] for d in deliveries]

    def status(parts, field):
        if any(p is None for p in parts):
            return "unavailable"
        if any(p["status"] == "pending" or p[field] is None for p in parts):
            return "pending"
        return "final"

    p_status, s_status = status(prim, "count"), status(sec, "numerator")
    return {
        "delivery_ids": [d["delivery_id"] for d in deliveries],
        "spend_usd": spend,
        "primary_status": p_status,
        "outcomes": sum(p["count"] for p in prim) if p_status == "final" else None,
        "primary_report_ids": [p["report_id"] for p in prim if p],
        "primary_settles_on": max([p["settles_on"] for p in prim if p and p["settles_on"]] or [None]),
        "secondary_status": s_status,
        "numerator": sum(s["numerator"] for s in sec) if s_status == "final" else None,
        "denominator": (sum(s["denominator"] for s in sec)
                        if s_status != "unavailable" and all(s["denominator"] is not None for s in sec)
                        else None),
        "secondary_report_ids": [s["report_id"] for s in sec if s],
        "secondary_settles_on": max([s["settles_on"] for s in sec if s and s["settles_on"]] or [None]),
    }


# ---- question facts -----------------------------------------------------------

def _fact(facts, kind, ad_id, scope_id):
    """Most specific accepted fact of `kind` for this ad and scope, or None."""
    best, rank = None, -1
    for f in facts or []:
        if f.get("kind") != kind:
            continue
        if f.get("ad_id") not in (None, ad_id) or f.get("scope_id") not in (None, scope_id):
            continue
        r = (f.get("ad_id") is not None) * 2 + (f.get("scope_id") is not None)
        if r > rank:
            best, rank = f, r
    return best


def contribution_from_limit(limit):
    # type: (Optional[Dict]) -> Optional[float]
    """Signed contribution per order from an in-force limit's reason (N9), e.g.
    ad-limit_737 -> 9.20. All 10 incentive cases use this sentence."""
    if not limit or not limit.get("reason"):
        return None
    m = _CONTRIBUTION.search(limit["reason"])
    return float(m.group(1)) if m else None


# ---- primary ------------------------------------------------------------------

def primary_metric(request, pooled, facts=None, limit=None):
    # type: (Dict, Dict, Optional[List[Dict]], Optional[Dict]) -> Tuple[Dict, Dict]
    """Returns (primary object, basis). basis says which inputs made the value."""
    name = request["objective"]
    if name not in UNITS:
        raise ValueError("unknown objective %r" % name)
    obj = {"name": name, "value": None, "unit": UNITS[name], "status": "unavailable"}
    basis = {}
    status, n, spend = pooled["primary_status"], pooled["outcomes"], pooled["spend_usd"]
    if status == "pending":
        obj["status"] = "pending"
        basis["pending_settles_on"] = pooled["primary_settles_on"]
        return obj, basis
    if status != "final":
        basis["reason"] = "no outcome report for the success event at as_of"
        return obj, basis

    if name == "max_confirmed_outcomes":
        obj.update(value=n, status="confirmed")
    elif name == "cost_per_outcome":
        if n > 0 and spend:
            obj.update(value=_num(spend / n), status="confirmed")
        else:
            basis["reason"] = "0 qualifying outcomes: no cost per outcome"
    else:  # net_value
        ad_id, scope_id = pooled["ad_id"], pooled["scope_id"]
        incentive = request.get("incentive_cost_usd")
        if incentive is not None:
            # D6 (S07): reservation price P from the in-force limit, floor(P * n / spend)
            # projected orders, (contribution - incentive) each, minus P. "At most one,
            # only if > 0 and the secondary is settled and passes" is allocation (B5).
            price = limit["max_spend_usd"] if limit else None
            contrib = contribution_from_limit(limit)
            source = limit["limit_id"] if contrib is not None else None
            if contrib is None:
                f = _fact(facts, "unit_value", ad_id, scope_id)
                if f is not None:
                    contrib, source = float(f["value"]), "question fact: " + f["found_in"]
            if price and contrib is not None and spend:
                projected = int(math.floor(_frac(price) * n / _frac(spend)))
                value = projected * (_frac(contrib) - _frac(incentive)) - _frac(price)
                obj.update(value=_num(float(value)), status="projected")
                basis.update(formula="floor(P*n/spend)*(c-incentive)-P", P=price, n=n,
                             spend=spend, projected_outcomes=projected, contribution=contrib,
                             incentive=incentive, contribution_source=source)
            else:
                basis["reason"] = "no reservation price or contribution term in force"
        else:
            unit, source = request.get("outcome_value_usd"), "request.outcome_value_usd"
            if unit is None:
                f = _fact(facts, "unit_value", ad_id, scope_id)
                if f is not None:
                    unit, source = float(f["value"]), "question fact: " + f["quote"]
            if unit is not None:
                value = n * _frac(unit) - _frac(spend)
                obj.update(value=_num(float(value)), status="confirmed")
                basis.update(formula="n*value-spend", n=n, unit_value=unit, spend=spend,
                             unit_value_source=source)
            else:
                basis["reason"] = "no per-outcome value in the request or the question"
    return obj, basis


# ---- secondary ----------------------------------------------------------------

def secondary_metric(request, pooled, bound=None):
    # type: (Dict, Dict, Optional[Dict]) -> Tuple[Dict, Dict]
    op, limit = request["secondary_operator"], request["secondary_limit_pct"]
    obj = {"name": request["secondary_metric"], "value": None, "unit": "percent",
           "status": "unavailable", "operator": op, "limit": limit, "meets_limit": None,
           "numerator": pooled["numerator"], "denominator": pooled["denominator"]}
    basis = {}
    status = pooled["secondary_status"]
    if status == "final":
        if pooled["denominator"]:
            obj.update(value=rate_pct(pooled["numerator"], pooled["denominator"]),
                       status="confirmed",
                       meets_limit=meets_limit(pooled["numerator"], pooled["denominator"], op, limit))
        else:
            basis["reason"] = "denominator is 0"
        return obj, basis
    if status != "pending":
        basis["reason"] = "no report for the request's secondary metric at as_of"
        return obj, basis

    obj["status"] = "pending"
    basis["pending_settles_on"] = pooled["secondary_settles_on"]
    if bound is None:
        return obj, basis
    # N11: the question bounds the pending result. Decide on the worst case (D4).
    v = bound["value"]
    known, unresolved, den = int(v["failures"]), int(v["unresolved"]), int(v["denominator"])
    if pooled["denominator"] is not None and pooled["denominator"] != den:
        basis["bound_rejected"] = ("question denominator %d != report denominator %d"
                                   % (den, pooled["denominator"]))
        return obj, basis
    lower_is_better = op in ("<=", "<")
    worst = known + unresolved if lower_is_better else known
    best = known if lower_is_better else known + unresolved
    obj.update(value=rate_pct(worst, den), status="projected", numerator=worst, denominator=den,
               meets_limit=meets_limit(worst, den, op, limit),
               best_case=rate_pct(best, den), worst_case=rate_pct(worst, den),
               max_additional_failures=tolerance(known, den, op, limit, unresolved))
    basis.update(bound_quote=bound["quote"], known=known, unresolved=unresolved)
    return obj, basis


# ---- the function to trace ----------------------------------------------------

def decision_row(deliveries, request, facts=None, limit=None):
    # type: (List[Dict], Dict, Optional[List[Dict]], Optional[Dict]) -> Dict
    """One ad in one scope -> its decision_metrics object.

    deliveries: that ad's get_performance rows in that scope (1, or 2 when pooled).
    facts: accepted question facts (Tools.facts). limit: the in-force ad limit for
    this (scope, ad), from Tools.get_limits(), or None.

    Returns {"row": <output object>, "refs": [record IDs], "basis": {...}}.
    case_58 ad_184 scope_241: delivery_698 + delivery_699 both pending ->
    primary value null, status pending, qualifying_outcomes null (D4).
    """
    ad_id, scope_id = deliveries[0]["ad_id"], deliveries[0]["scope_id"]
    pooled = pool(deliveries)
    pooled.update(ad_id=ad_id, scope_id=scope_id)
    primary, p_basis = primary_metric(request, pooled, facts, limit)
    bound = _fact(facts, "secondary_bound", ad_id, scope_id)
    if bound is not None and not isinstance(bound.get("value"), dict):
        bound = None
    secondary, s_basis = secondary_metric(request, pooled, bound)
    # numerator/denominator only when the question asks for counts (S07 decision,
    # plan.md B4; samples case_636/637). The model records a report_counts fact.
    counts = _fact(facts, "report_counts", ad_id, scope_id)
    if counts is None or counts.get("value") is False:
        # still kept in the basis, so B6 findings and evidence can quote the counts
        s_basis.update(numerator=secondary.pop("numerator"),
                       denominator=secondary.pop("denominator"))
    row = {
        "ad_variant_id": ad_id,
        "scope": {"scope_id": scope_id},
        "spend_usd": _num(pooled["spend_usd"]),
        "qualifying_outcomes": pooled["outcomes"],
        "primary": primary,
        "secondary": secondary,
    }
    refs = (pooled["delivery_ids"] + pooled["primary_report_ids"] + pooled["secondary_report_ids"]
            + ([limit["limit_id"]] if limit else []))
    return {"row": row, "refs": refs,
            "basis": {"delivery_ids": pooled["delivery_ids"], "primary": p_basis,
                      "secondary": s_basis}}


def decision_rows(performance, request, facts=None, limits=None):
    # type: (Dict, Dict, Optional[List[Dict]], Optional[List[Dict]]) -> List[Dict]
    """Every client ad in every eligible scope, in delivery order.

    performance: Tools.get_performance(); limits: Tools.get_limits()["limits"].
    Peer and reference deliveries and ineligible scopes are evidence only (T5a, T11).
    """
    groups = {}  # type: Dict[Tuple[str, str], List[Dict]]
    for d in performance["deliveries"]:
        if d["role"] == "client" and d["scope_eligible"]:
            groups.setdefault((d["ad_id"], d["scope_id"]), []).append(d)
    by_key = {(l["scope_id"], l["ad_id"]): l for l in limits or []}
    return [decision_row(ds, request, facts, by_key.get((scope, ad)))
            for (ad, scope), ds in groups.items()]
