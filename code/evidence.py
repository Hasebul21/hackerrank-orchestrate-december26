"""Code-written evidence refs (S11, at the user's request: option "code-added refs").

Only records the code used for the plan, each with a short detail built from the
record's own values:
- the case (budget and secondary limit),
- each eligible scope (its cap),
- for every decision row (one ad in one scope, B4): its outcome and secondary
  report(s) and the ad limit in force; the delivery itself only when the row is funded,
- the ad limit that stopped a booking (B5),
- each analyzed comparison (B6) and any limit a proposed test's facts came from.

Ineligible scopes and peer deliveries are left out: the plan never funds them.
agent.build_row() keeps the model's refs first and adds these for IDs the model
did not cite; the code-only row (fallback) gets these alone.
"""
from typing import Dict, List


def _usd(x):
    if x is None:
        return "no cap"
    return ("$%d" % x) if float(x).is_integer() else ("$%.2f" % x)


def _pct(x):
    return ("%d%%" % x) if float(x).is_integer() else ("%.2f%%" % x)


def _where(ad_id, scope_id, region):
    return "%s in %s%s" % (ad_id, scope_id, " (%s)" % region if region else "")


def code_refs(request, plan, performance, scopes, limits):
    # type: (Dict, Dict, Dict, List[Dict], List[Dict]) -> List[Dict]
    """performance: Tools.get_performance(); scopes: Tools.get_scopes()["scopes"];
    limits: Tools.get_limits()["limits"]. Returns [{"source_id", "detail"}], no repeats."""
    out, seen = [], set()

    def add(source_id, detail):
        if source_id and source_id not in seen:
            seen.add(source_id)
            out.append({"source_id": source_id, "detail": detail})

    metric, op, lim = (request["secondary_metric"], request["secondary_operator"],
                       request["secondary_limit_pct"])
    add(request["case_id"], "Budget %s; %s must stay %s %s."
        % (_usd(request["budget_usd"]), metric, op, _pct(lim)))
    for s in scopes:
        if s.get("eligible"):
            add(s["scope_id"], "Eligible scope %s, %s; cap %s."
                % (s.get("region"), s.get("channel"), _usd(s.get("cap_usd"))))

    by_delivery = {d["delivery_id"]: d for d in performance["deliveries"]}
    limit_by_id = {x["limit_id"]: x for x in limits}
    funded = {(a["ad_variant_id"], a["scope"]["scope_id"]) for a in plan["allocations"]}

    def reports(delivery_ids):
        for did in delivery_ids:
            d = by_delivery.get(did)
            if d is None:
                continue
            where = _where(d["ad_id"], d["scope_id"], d.get("region"))
            p = d.get("primary")
            if p:
                add(p["report_id"], "%s: %s %s." % (
                    where, p["count"], p["event"]) if p["status"] != "pending" and p["count"]
                    is not None else "%s: %s count pending until %s." % (
                        where, p["event"], p["settles_on"]))
            s = d.get("secondary")
            if s:
                add(s["report_id"], "%s: %s %s/%s = %s." % (
                    where, metric, s["numerator"], s["denominator"], _pct(s["rate_pct"]))
                    if s["status"] != "pending" and s["numerator"] is not None
                    and s["rate_pct"] is not None
                    else "%s: %s pending until %s." % (where, metric, s["settles_on"]))

    for row, basis in zip(plan["decision_metrics"], plan["metric_basis"]):
        key = (row["ad_variant_id"], row["scope"]["scope_id"])
        if key in funded:
            for did in basis["delivery_ids"]:
                d = by_delivery.get(did)
                if d is not None:
                    add(did, "%s: %s spent, delivered %s." % (
                        _where(d["ad_id"], d["scope_id"], d.get("region")),
                        _usd(d["spend_usd"]), d["delivery_date"]))
        reports(basis["delivery_ids"])
        for rid in basis["refs"]:
            if rid in limit_by_id:
                x = limit_by_id[rid]
                add(rid, "%s: ad limit %s%s." % (
                    _where(x["ad_id"], x["scope_id"], None), _usd(x["max_spend_usd"]),
                    "" if x.get("remaining_capacity") is None
                    else ", remaining capacity %s" % x["remaining_capacity"]))

    for step in plan["booking_steps"]:
        lid = step["stopped_by"].split()[-1]
        if lid in limit_by_id and step["usd"]:
            x = limit_by_id[lid]
            add(lid, "%s: ad limit %s bounded the booking." % (
                _where(x["ad_id"], x["scope_id"], None), _usd(x["max_spend_usd"])))

    basis = plan.get("comparison_basis") or {}
    for a in basis.get("analyzed", []):
        arms = " vs ".join("/".join(arm["ad_ids"]) for arm in a["arms"])
        add(a["comparison_id"], "Completed comparison: %s." % arms)
        for arm in a["arms"]:
            reports(arm["delivery_ids"])
    for rid in basis.get("proposed_refs", []):
        if rid in limit_by_id:
            add(rid, "Limit reason that gives the proposed test's terms.")
    return out


def merge(model_refs, code_refs_):
    # type: (List[Dict], List[Dict]) -> List[Dict]
    """The model's refs first (its words), then code refs for IDs it did not cite."""
    have = {r["source_id"] for r in model_refs}
    return list(model_refs) + [r for r in code_refs_ if r["source_id"] not in have]
