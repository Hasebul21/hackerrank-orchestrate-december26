"""Code-written evidence refs (S11, at the user's request: option "code-added refs").

Only records the code used for the plan, each with a short detail built from the
record's own values:
- the case (budget and secondary limit),
- each eligible scope (its cap),
- for every decision row (one ad in one scope, B4): its delivery (spend; for an
  unfunded row also why it was not funded: D18), its outcome and secondary report(s)
  and the ad limit in force,
- the ad limit that stopped a booking (B5),
- each analyzed comparison (B6) and any limit a proposed test's facts came from,
- the ad record (copy and CTA) of an ad whose own text the plan used (D18): an ad
  with an accepted required_wording fact here, and (agent.build_row) the ad of each
  accepted creative recommendation.

Ineligible scopes and peer deliveries are left out: the plan never funds them.
agent.build_row() keeps the model's refs first and adds these for IDs the model
did not cite; the code-only row (fallback) gets these alone.
"""
from typing import Dict, List, Optional


def _usd(x):
    if x is None:
        return "no cap"
    return ("$%d" % x) if float(x).is_integer() else ("$%.2f" % x)


def _pct(x):
    return ("%d%%" % x) if float(x).is_integer() else ("%.2f%%" % x)


def _where(ad_id, scope_id, region):
    return "%s in %s%s" % (ad_id, scope_id, " (%s)" % region if region else "")


def _clip(text, n=160):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def ad_refs(ad_ids, ads):
    # type: (List[str], Dict[str, Dict]) -> List[Dict]
    """D18: one ref per ad ID (in order, no repeats) with the ad's own copy and CTA.
    ads: Tools._ads (the case's campaign ads and peers); unknown IDs are skipped."""
    out, seen = [], set()
    for ad_id in ad_ids:
        ad = ads.get(ad_id) if ad_id else None
        if ad is None or ad_id in seen:
            continue
        seen.add(ad_id)
        copy = ('copy "%s"' % _clip(ad.get("ad_copy"))) if ad.get("ad_copy") else "no ad copy"
        cta = ('CTA "%s"' % _clip(ad.get("cta"), 60)) if ad.get("cta") else "no CTA"
        out.append({"source_id": ad_id, "detail": "%s ad %s: %s; %s." % (
            ad.get("brand") or "", ad_id, copy, cta)})
    return out


def wording_ad_ids(facts):
    # type: (List[Dict]) -> List[str]
    """Ads with an accepted required_wording fact (D16), in the order recorded."""
    return [f["ad_id"] for f in facts or [] if f.get("kind") == "required_wording"
            and f.get("ad_id")]


def _not_funded_reasons(plan):
    """(ad, scope) -> why the plan gave it nothing: a failed rule (allocate.candidates)
    or no room left when its turn came (a booking step of $0)."""
    out = {}
    for d in plan.get("not_funded", []):
        out.setdefault((d["ad_variant_id"], d["scope_id"]), d["reason"])
    for s in plan.get("booking_steps", []):
        if not s["usd"]:
            out.setdefault((s["ad_variant_id"], s["scope_id"]), "no room: %s" % s["stopped_by"])
    return out


def code_refs(request, plan, performance, scopes, limits, ads=None):
    # type: (Dict, Dict, Dict, List[Dict], List[Dict], Optional[Dict[str, Dict]]) -> List[Dict]
    """performance: Tools.get_performance(); scopes: Tools.get_scopes()["scopes"];
    limits: Tools.get_limits()["limits"]; ads: Tools._ads (for D18 ad refs).
    Returns [{"source_id", "detail"}], no repeats."""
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
    why_not = _not_funded_reasons(plan)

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
        # D18: every decision row's delivery (the spend side of its cost), not only funded
        tail = "" if key in funded else "; not funded: %s" % why_not.get(key, "no booking")
        for did in basis["delivery_ids"]:
            d = by_delivery.get(did)
            if d is not None:
                add(did, "%s: %s spent, delivered %s%s." % (
                    _where(d["ad_id"], d["scope_id"], d.get("region")),
                    _usd(d["spend_usd"]), d["delivery_date"], tail))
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
    if ads:
        for ref in ad_refs(wording_ad_ids(plan.get("question_facts")), ads):
            add(ref["source_id"], ref["detail"])
    return out


def merge(model_refs, code_refs_):
    # type: (List[Dict], List[Dict]) -> List[Dict]
    """The model's refs first (its words), then code refs for IDs it did not cite."""
    have = {r["source_id"] for r in model_refs}
    return list(model_refs) + [r for r in code_refs_ if r["source_id"] not in have]
