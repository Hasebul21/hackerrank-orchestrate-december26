"""Read-only tools for the runtime model, bound to one request (plan.md §3, B3).

A `Tools` object is built per case. No tool takes a case_id, so a call can never
read another case's records (plan.md T8). Every record comes from data.py and
passes its `visible(as_of)` filter: inclusive cutoff, latest snapshot wins
(DECISIONS.md D9); ad limits need reported_on and effective_on <= as_of (D10).

Tools return plain JSON-ready dicts. Numbers here are raw counts and spends;
metrics, meets_limit and the allocation are computed in B4-B6 (compute_plan).
"""
import base64
import os
import re
import subprocess
import tempfile
from typing import Dict, List, Optional

import allocate
import comparisons
import evidence
import metrics
from data import Dataset, latest_report

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_FRAMES_DIR = os.path.join(CODE_DIR, "..", ".cache", "frames")
IMAGE_EXT = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
             ".webp": "image/webp", ".gif": "image/gif"}
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm")
FACT_KINDS = ("min_outcomes", "required_wording", "unit_value", "secondary_bound",
              "report_counts", "test_requested", "test_price", "test_date", "test_deadline",
              "other")
TEST_FACTS = ("test_requested", "test_price", "test_date", "test_deadline")  # B6, D13
BOUND_KEYS = ("failures", "unresolved", "denominator")  # secondary_bound (N11, case_642)
_DELIVERY_ID = re.compile(r"\bdelivery_\d+\b")


def _rate_pct(numerator, denominator):
    if numerator is None or not denominator:
        return None
    return round(100.0 * numerator / denominator, 2)


def _norm(text):
    # Verbatim up to whitespace and quote style: the question uses curly quotes.
    text = (text or "").replace("“", '"').replace("”", '"').replace("’", "'")
    return re.sub(r"\s+", " ", text).strip()


def _snapshot(rows, value_field):
    """Latest visible snapshot of one delivery's event or metric (D9).

    case_43 delivery_820: outcome-report_1642 (pending, 03-21) and
    outcome-report_1643 (20, reported on as_of 03-24) -> 1643, with 1642 listed
    as an earlier snapshot.
    """
    rows = sorted(rows, key=lambda r: r["reported_on"])
    last = rows[-1]
    return last, [r["report_id"] for r in rows[:-1]], ("pending" if last[value_field] is None
                                                        else "final")


_NUMBER_TEXT = re.compile(r"^\s*\$?\s*(-?\d+(?:\.\d+)?)\s*$")


def as_number(value):
    """A JSON number, or a string that is only a number ("22", "22.0", "$22"), as a
    number; anything else unchanged. S11: Haiku sent "22" for 12 turns (case_36,
    case_158, case_569); the quote check still decides whether the fact is accepted."""
    if isinstance(value, str):
        m = _NUMBER_TEXT.match(value)
        if m:
            x = float(m.group(1))
            return int(x) if x.is_integer() else x
    return value


def wording_sentence_is_a_test(quote, question):
    # type: (str, str) -> bool
    """True when the question sentence(s) holding the quote ask for a test (D13 words),
    so a wording there belongs to the test, not to today's rollout (case_50)."""
    q, text = _norm(quote), _norm(question)
    start = text.find(q)
    if not q or start < 0:
        return False
    for sent in re.split(r"(?<=[.?!])\s+", text):
        pos = text.find(sent)
        if pos <= start + len(q) and start <= pos + len(sent):
            if comparisons.asks_for_test(sent):
                return True
    return False


def check_unit_value(value, quote, ad_id=None):
    # type: (object, str, Optional[str]) -> Optional[str]
    """None if a unit_value fact is backed by its quote; else the error (T1, S10).

    The value must be a number written in the quote ($22 for "$22 per qualifying
    unit for ad_09"); a negative value also needs a minus sign or the word
    negative. If the fact names an ad and the quote names any ad, the quote must
    name that ad, so "$25 for ad_11" cannot set ad_09's value (case_36).
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return ("unit_value value must be a JSON number such as 22 (not text); got %r"
                % (value,))
    if not comparisons._mentions_number(quote, abs(value)):
        return "unit_value %s is not written in the quote" % value
    if value < 0 and not re.search(r"[-−]\s*\$?\s*\d|\bnegative\b", quote, re.I):
        return "unit_value %s is negative but the quote has no minus sign" % value
    named = sorted(set(re.findall(r"\bad_\d+\b", quote)))
    if ad_id and named and ad_id not in named:
        return "the quote names %s, not %s" % (", ".join(named), ad_id)
    return None


def check_min_outcomes(value, quote):
    # type: (object, str) -> Optional[str]
    """None if a min_outcomes fact is backed by its quote; else the error (S10).

    The value must be a whole number of at least 1, written in the quote as a
    count: digits not after "$" and not before "%", or a number word ("two").
    case_43: "Require at least 9 confirmed outcomes" gives 9, never 500; "at
    least $40 of media per arm" and "at least 90%" give no count.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return "min_outcomes value must be a whole number of at least 1"
    for m in re.finditer(r"(?<![\d.$])(\d+(?:\.\d+)?)(?![\d.]*\s*%)", quote):
        if float(m.group(1)) == value:
            return None
    word = comparisons._NUMBER_WORDS.get(value)
    if word and re.search(r"\b%s\b" % word, quote, re.I):
        return None
    return "min_outcomes %s is not written in the quote as a count" % value


class Tools(object):
    def __init__(self, ds, request, frames_dir=DEFAULT_FRAMES_DIR):
        # type: (Dataset, Dict, str) -> None
        self.ds = ds
        self.req = request
        self.case_id = request["case_id"]
        self.as_of = request["as_of"]
        self.frames_dir = os.path.abspath(frames_dir)
        self.facts = []  # type: List[Dict]
        self._ads = {a["ad_id"]: a for a in ds.ads(request["campaign_id"])}

    # ---- get_brief ----------------------------------------------------------
    def get_brief(self):
        folder = os.path.join(self.ds.root, "campaign_briefs")
        tag = "`%s`" % self.req["campaign_id"]
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                text = fh.read()
            if tag in text:
                return {"campaign_id": self.req["campaign_id"], "file": "campaign_briefs/" + name,
                        "text": text}
        return {"campaign_id": self.req["campaign_id"], "file": None, "text": None}

    # ---- get_scopes ---------------------------------------------------------
    def get_scopes(self):
        """Every scope of the case. Only `fundable` ones may get money (T5a, N12:
        eligibility is per scope_id, never per region)."""
        out = []
        for s in self.ds.scopes(self.case_id):
            row = dict(s)
            row["eligible"] = bool(s["eligible"])
            row["fundable"] = bool(s["eligible"])
            row["cap_usd"] = s["max_spend_usd"]  # None = no scope cap (N5)
            out.append(row)
        return {"case_id": self.case_id, "budget_usd": self.req["budget_usd"], "scopes": out}

    # ---- get_performance ----------------------------------------------------
    def _deliveries(self):
        """Client deliveries in the case's scopes, peer deliveries of the
        campaign's peer ads, and any delivery the question names (T11)."""
        named = sorted(set(_DELIVERY_ID.findall(self.req["question"] or "")))
        rows = {d["delivery_id"]: d for d in self.ds.deliveries(self.case_id, self.as_of)}
        for d in self.ds.peer_deliveries(self.req["campaign_id"], self.as_of):
            rows.setdefault(d["delivery_id"], d)
        for d in self.ds.deliveries_by_ids(named, self.as_of):
            rows.setdefault(d["delivery_id"], d)
        return [rows[k] for k in sorted(rows, key=lambda x: int(x.split("_")[1]))], named

    def get_performance(self):
        """Each delivery from first interaction to the qualifying outcome.

        Order: impressions, clicks, interactions, video starts, then funnel-stage
        events (largest count first), then the success event. Only stage
        `outcome` rows with event == success_event are `primary` (N3); a pending
        snapshot is status `pending` with count null, never 0 (T6, D4).
        Secondary rows are kept only for the request's secondary_metric (N4).
        """
        deliveries, named = self._deliveries()
        ids = [d["delivery_id"] for d in deliveries]
        scopes = self.ds.scopes_by_ids(sorted({d["scope_id"] for d in deliveries}))
        outcomes = self.ds.reports_for("outcome_reports", ids, self.as_of)
        seconds = self.ds.reports_for("secondary_reports", ids, self.as_of)
        success, metric = self.req["success_event"], self.req["secondary_metric"]

        out = []
        for d in deliveries:
            did, scope = d["delivery_id"], scopes.get(d["scope_id"], {})
            ad = self._ads.get(d["ad_id"], {})
            own = scope.get("case_id") == self.case_id
            funnel = [{"step": f, "count": d[f]}
                      for f in ("impressions", "clicks", "interactions", "video_starts")
                      if d[f] is not None]
            by_event = {}
            for r in outcomes:
                if r["delivery_id"] == did:
                    by_event.setdefault((r["stage"], r["event"]), []).append(r)
            primary, other_outcomes, funnel_events = None, [], []
            for (stage, event), rows in sorted(by_event.items()):
                last, earlier, status = _snapshot(rows, "count")
                item = {"report_id": last["report_id"], "event": event, "count": last["count"],
                        "status": status, "reported_on": last["reported_on"],
                        "settles_on": last["settles_on"],
                        "definition": last["measurement_definition"],
                        "earlier_snapshots": earlier}
                if stage == "outcome" and event == success:
                    primary = item
                elif stage == "outcome":
                    item["label"] = "outcome, other event: not primary"
                    other_outcomes.append(item)
                else:
                    item["label"] = "funnel: never primary"
                    funnel_events.append(item)
            funnel_events.sort(key=lambda x: -(x["count"] if x["count"] is not None else -1))
            for f in funnel_events:
                funnel.append({"step": f["event"], "count": f["count"], "stage": "funnel",
                               "report_id": f["report_id"], "label": f["label"],
                               "definition": f["definition"]})

            secondary, ignored = None, []
            mine = [r for r in seconds if r["delivery_id"] == did]
            same = [r for r in mine if r["metric"] == metric]
            ignored = [{"report_id": r["report_id"], "metric": r["metric"],
                        "label": "other metric: not the request's secondary"}
                       for r in mine if r["metric"] != metric]
            if same:
                last, earlier, status = _snapshot(same, "numerator")
                secondary = {"report_id": last["report_id"], "metric": metric,
                             "numerator": last["numerator"], "denominator": last["denominator"],
                             "rate_pct": _rate_pct(last["numerator"], last["denominator"]),
                             "status": status, "window_days": last["window_days"],
                             "reported_on": last["reported_on"],
                             "settles_on": last["settles_on"], "earlier_snapshots": earlier}

            out.append({
                "delivery_id": did, "ad_id": d["ad_id"],
                "ad_source": ad.get("ad_source"), "brand": ad.get("brand"),
                "scope_id": d["scope_id"], "scope_case_id": scope.get("case_id"),
                "role": "client" if own else "peer",
                "scope_eligible": bool(scope.get("eligible")) if own else False,
                "named_in_question": did in named,
                "region": scope.get("region"), "audience": scope.get("audience"),
                "channel": scope.get("channel"), "language": scope.get("language"),
                "delivery_date": d["delivery_date"], "spend_usd": d["spend_usd"],
                "funnel": funnel,
                "primary": primary,
                "other_outcome_events": other_outcomes,
                "secondary": secondary,
                "secondary_ignored": ignored,
            })
        return {"case_id": self.case_id, "as_of": self.as_of, "success_event": success,
                "secondary_metric": metric, "secondary_operator": self.req["secondary_operator"],
                "secondary_limit_pct": self.req["secondary_limit_pct"], "deliveries": out}

    # ---- get_limits ---------------------------------------------------------
    def get_limits(self):
        """Ad limits in force at as_of (D10), one per (scope, ad), with the full
        reason text (N9). `blocks` is true for a $0 cap or 0 capacity (T5c)."""
        in_force = self.ds.limits_in_force(self.case_id, self.as_of)
        visible = self.ds.ad_limits(self.case_id, self.as_of)
        out = []
        for key in sorted(in_force):
            lim = in_force[key]
            older = sorted(r["limit_id"] for r in visible
                           if (r["scope_id"], r["ad_id"]) == key and r["limit_id"] != lim["limit_id"])
            out.append({"limit_id": lim["limit_id"], "scope_id": lim["scope_id"],
                        "ad_id": lim["ad_id"], "max_spend_usd": lim["max_spend_usd"],
                        "remaining_capacity": lim["remaining_capacity"],
                        "effective_on": lim["effective_on"], "reported_on": lim["reported_on"],
                        "blocks": lim["max_spend_usd"] == 0 or lim["remaining_capacity"] == 0,
                        "replaces": older, "reason": lim["reason"]})
        return {"case_id": self.case_id, "as_of": self.as_of, "limits": out}

    # ---- get_ab_tests -------------------------------------------------------
    def get_ab_tests(self):
        """Comparisons visible at as_of on this case's deliveries, arms grouped;
        an arm with several deliveries lists them all (N8)."""
        ids = [d["delivery_id"] for d in self._deliveries()[0]]
        tests = {}  # type: Dict[str, Dict]
        for r in self.ds.reports_for("ab_tests", ids, self.as_of):
            t = tests.setdefault(r["comparison_id"], {"comparison_id": r["comparison_id"],
                                                      "reported_on": r["reported_on"], "arms": {}})
            arm = t["arms"].setdefault(r["arm_id"], {"arm_id": r["arm_id"], "delivery_ids": [],
                                                    "assignment_method": r["assignment_method"],
                                                    "changed_element": r["changed_element"],
                                                    "held_fixed": r["held_fixed"]})
            arm["delivery_ids"].append(r["delivery_id"])
            t["reported_on"] = max(t["reported_on"], r["reported_on"])
        out = []
        for cid in sorted(tests):
            t = tests[cid]
            t["arms"] = [t["arms"][a] for a in sorted(t["arms"])]
            out.append(t)
        return {"case_id": self.case_id, "as_of": self.as_of, "comparisons": out}

    # ---- get_creative -------------------------------------------------------
    def get_creative(self, ad_id, images=False):
        """Copy, CTA, media files and video segments of one campaign or peer ad.

        Missing copy, CTA or media come back as null and are listed in
        `missing` (T7). With images=True, static images are returned as image
        files and videos as one frame per segment midpoint (D2, changed in S10:
        ad_13 -> 1.5, 3.5, 5.9, 8.902 s), each with its segment bounds; a video
        without segments gets 0 s and its midpoint.
        """
        ad = self._ads.get(ad_id)
        if ad is None:
            return {"error": "%s is not an ad of %s" % (ad_id, self.req["campaign_id"])}
        media = []
        for path in ad["media_files"]:
            full = os.path.join(self.ds.root, path)
            kind = ("video" if path.lower().endswith(VIDEO_EXT) else
                    "image" if os.path.splitext(path.lower())[1] in IMAGE_EXT else "other")
            media.append({"path": path, "kind": kind, "exists": os.path.isfile(full)})
        mine = [d["delivery_id"] for d in self._deliveries()[0] if d["ad_id"] == ad_id]
        segments = sorted(self.ds.reports_for("video_segment_metrics", mine, self.as_of),
                          key=lambda s: (s["delivery_id"], s["segment_start_ms"]))
        result = {
            "ad_id": ad_id, "ad_source": ad["ad_source"], "brand": ad["brand"],
            "copy": ad["ad_copy"] or None, "cta": ad["cta"] or None, "media": media,
            "missing": [n for n, v in (("copy", ad["ad_copy"]), ("cta", ad["cta"]),
                                       ("media", ad["media_files"])) if not v],
            "video_segments": [{k: s[k] for k in ("segment_report_id", "delivery_id",
                                                  "segment_start_ms", "segment_end_ms",
                                                  "playbacks_at_start", "playbacks_at_end",
                                                  "cta_clicks")} for s in segments],
            "images": [],
        }
        if images:
            result["images"] = self._images(ad_id, media, segments)
        return result

    def _images(self, ad_id, media, segments):
        out = []
        for m in media:
            if not m["exists"]:
                continue
            full = os.path.join(self.ds.root, m["path"])
            if m["kind"] == "image":
                out.append({"file": full, "source": m["path"], "time_s": None, "segment_ids": [],
                            "segment_s": None})
            elif m["kind"] == "video":
                # D2 (changed in S10): one frame at each segment's midpoint, because a
                # frame at the start can still show the previous shot (case_34 ad_13
                # at 4.0 s). Same bounds on several deliveries share one frame.
                mids = {}  # type: Dict[tuple, List[str]]
                for s in segments:
                    key = (s["segment_start_ms"], s["segment_end_ms"])
                    mids.setdefault(key, []).append(s["segment_report_id"])
                if not mids:
                    mids = {(0, 0): [], (int(video_duration_s(full) * 500),) * 2: []}
                for start, end in sorted(mids):
                    ms = (start + end) // 2
                    frame = extract_frame(full, ms, self.frames_dir, ad_id)
                    if frame:
                        out.append({"file": frame, "source": m["path"], "time_s": ms / 1000.0,
                                    "segment_ids": mids[(start, end)],
                                    "segment_s": ([start / 1000.0, end / 1000.0]
                                                  if mids[(start, end)] else None)})
        return out

    # ---- question facts and the plan ---------------------------------------
    def record_question_fact(self, kind, value, quote, ad_id=None, scope_id=None,
                             effective_on=None, applies_to=None):
        """Store one fact from the question. Accepted only if `quote` appears
        verbatim in the question or in an in-force limit's reason (plan.md §3)."""
        if kind not in FACT_KINDS:
            return {"accepted": False, "error": "kind must be one of %s" % ", ".join(FACT_KINDS)}
        if kind in ("unit_value", "min_outcomes"):
            value = as_number(value)
        if kind == "required_wording":
            if applies_to not in ("rollout", "test"):
                return {"accepted": False, "error": "required_wording needs applies_to: 'rollout' "
                        "when the question makes the wording a condition for funding today's "
                        "booking, 'test' when it is for a future test or creative idea"}
            if not ad_id or not isinstance(value, bool):
                return {"accepted": False, "error": "required_wording needs ad_id and value "
                        "true or false"}
            if applies_to == "rollout" and wording_sentence_is_a_test(quote, self.req["question"]):
                return {"accepted": False, "error": "this wording is part of the question's test "
                        "request, so it cannot remove an ad from today's rollout; record it with "
                        "applies_to 'test'"}
        if kind == "secondary_bound":
            ok = (isinstance(value, dict) and set(value) == set(BOUND_KEYS)
                  and all(isinstance(value[k], int) and not isinstance(value[k], bool)
                          and value[k] >= 0 for k in BOUND_KEYS)
                  and value["denominator"] > 0
                  and value["failures"] + value["unresolved"] <= value["denominator"])
            if not ok:
                return {"accepted": False, "error": "secondary_bound value must be {%s} as "
                        "non-negative integers, failures + unresolved <= denominator"
                        % ", ".join(BOUND_KEYS)}
            # S11: the counts must come from the quote (case_01 recorded {0, 0, 28} from a
            # sentence with no number). The failures and the base, or the reviewed count
            # (base - unresolved), must be written there: case_642 "0 misroutes among the
            # 98 adjudicated checkouts" for {0, 2, 100}.
            base = (value["denominator"], value["denominator"] - value["unresolved"])
            if not (comparisons._mentions_number(quote, value["failures"])
                    and any(comparisons._mentions_number(quote, n) for n in base)):
                return {"accepted": False, "error": "secondary_bound: the quote must write the "
                        "failure count and the base (or the reviewed count); quote the sentence "
                        "that gives them"}
        if kind in TEST_FACTS:
            err = comparisons.check_test_fact(kind, value, _norm(quote))
            if err:
                return {"accepted": False, "error": err}
        if kind == "unit_value":
            err = check_unit_value(value, _norm(quote), ad_id)
            if err:
                return {"accepted": False, "error": err}
        if kind == "min_outcomes":
            err = check_min_outcomes(value, _norm(quote))
            if err:
                return {"accepted": False, "error": err}
        q = _norm(quote)
        found = None
        if q and q in _norm(self.req["question"]):
            found = "question"
        else:
            for lim in self.get_limits()["limits"]:
                if q and q in _norm(lim["reason"]):
                    found = lim["limit_id"]
                    break
        if found is None:
            return {"accepted": False, "error": "quote not found verbatim in the question or an "
                                                "in-force limit reason"}
        if effective_on is not None and effective_on > self.as_of:
            return {"accepted": False, "error": "effective_on %s is after as_of %s"
                                                % (effective_on, self.as_of)}
        fact = {"kind": kind, "value": value, "quote": quote, "found_in": found,
                "ad_id": ad_id, "scope_id": scope_id, "effective_on": effective_on}
        if kind == "required_wording":
            fact["applies_to"] = applies_to
            # S11: a newer check of the same ad, scope and use replaces the earlier one, so
            # the model can correct itself (case_303 recorded ad_33 false, then true).
            same = (ad_id, scope_id, applies_to)
            self.facts = [f for f in self.facts if f["kind"] != "required_wording"
                          or (f["ad_id"], f["scope_id"], f.get("applies_to")) != same]
        self.facts.append(fact)
        return {"accepted": True, "fact": fact}

    def compute_plan(self):
        """decision_metrics (B4, metrics.decision_rows), the allocation (B5,
        allocate.allocate; D12) and comparisons (B6, comparisons.comparisons; D13).
        Code owns every number. A proposed test never changes the allocation."""
        limits = self.get_limits()["limits"]
        perf = self.get_performance()
        scopes = self.ds.scopes(self.case_id)
        rows = metrics.decision_rows(perf, self.req, self.facts, limits)
        plan = allocate.allocate(rows, self.req, scopes, limits, self.facts)
        cmp_ = comparisons.comparisons(self.req, self.facts, self.get_ab_tests(), perf, rows,
                                       plan, scopes, limits)
        proposed = cmp_["proposed"]
        out = {"allocations": plan["allocations"],
                "unallocated_budget_usd": plan["unallocated_budget_usd"],
                "booking_steps": plan["steps"], "ranking": plan["ranking"],
                "not_funded": plan["dropped"],
                "blocks": plan["blocks"],  # D19: one complete block, with projected counts
                "decision_metrics": [r["row"] for r in rows],
                "metric_basis": [dict(r["basis"], refs=r["refs"]) for r in rows],
                "comparisons": cmp_["rows"],
                "comparison_basis": {
                    "test_requested": cmp_["test_requested"],
                    "analyzed": [{"comparison_id": a["row"]["comparison_id"], "arms": a["arms"],
                                  "elements_changed": a["elements"], "refs": a["refs"]}
                                 for a in cmp_["analyzed"]],
                    "proposed_steps": proposed["steps"] if proposed else [],
                    "proposed_refs": proposed["refs"] if proposed else []},
                "rationale_sentence": cmp_["rationale_sentence"],
                "question_facts": self.facts}
        out["missing_value_sentence"] = missing_value_sentence(self.req, rows, self.facts)
        # S11: refs for the records the code used; merged after the model's (agent.build_row)
        out["evidence_refs"] = evidence.code_refs(self.req, out, perf, self.get_scopes()["scopes"],
                                                  limits, ads=self._ads)
        return out

    # ---- dispatch for the model loop ----------------------------------------
    def call(self, name, args=None):
        args = args or {}
        fn = {"get_brief": self.get_brief, "get_scopes": self.get_scopes,
              "get_performance": self.get_performance, "get_limits": self.get_limits,
              "get_ab_tests": self.get_ab_tests, "get_creative": self.get_creative,
              "record_question_fact": self.record_question_fact,
              "compute_plan": self.compute_plan}.get(name)
        if fn is None:
            return {"error": "unknown tool: %s" % name}
        try:
            return fn(**args)
        except TypeError as exc:
            return {"error": "bad arguments for %s: %s" % (name, exc)}


def missing_value_sentence(request, rows, facts):
    # type: (Dict, List[Dict], List[Dict]) -> Optional[str]
    """S11: a net_value case whose per-unit value lives only in the question (no
    outcome_value_usd, no incentive) and has no accepted unit_value fact for some ad.
    The rationale must say so (verifier T4; code fallback rationale)."""
    if (request.get("objective") != "net_value" or request.get("outcome_value_usd") is not None
            or request.get("incentive_cost_usd") is not None):
        return None
    have = {f.get("ad_id") for f in facts if f.get("kind") == "unit_value"}
    if None in have:
        return None
    ads = sorted({r["row"]["ad_variant_id"] for r in rows} - have,
                 key=lambda a: int(a.split("_")[1]))
    if not ads:
        return None
    return ("The per-unit value the question gives for %s was not applied, so %s net value "
            "cannot be computed and %s not funded." % (
                ", ".join(ads), "its" if len(ads) == 1 else "their",
                "it is" if len(ads) == 1 else "they are"))


# ---- video frames (D2) ------------------------------------------------------
def _ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def video_duration_s(path):
    # type: (str) -> float
    proc = subprocess.run([_ffmpeg(), "-hide_banner", "-i", path],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr.decode("utf-8", "replace"))
    if not m:
        return 0.0
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def extract_frame(video, ms, frames_dir, ad_id):
    # type: (str, int, str, str) -> Optional[str]
    """One JPEG at `ms`, cached in .cache/frames/ by ad, file and time."""
    stem = os.path.splitext(os.path.basename(video))[0]
    out = os.path.join(frames_dir, "%s__%s__%06d.jpg" % (ad_id, stem, ms))
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        return out
    os.makedirs(frames_dir, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".jpg", dir=frames_dir)
    os.close(fd)
    try:
        for t in (ms / 1000.0, max(ms / 1000.0 - 0.1, 0)):  # a frame exactly at the end may not exist
            subprocess.run([_ffmpeg(), "-v", "error", "-y", "-ss", "%.3f" % t, "-i", video,
                            "-frames:v", "1", "-q:v", "3", tmp],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if os.path.getsize(tmp) > 0:
                os.replace(tmp, out)  # atomic, safe with parallel workers
                return out
        return None
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def image_part(path):
    # type: (str) -> Dict
    """OpenRouter image input part (base64 data URL) for one image file."""
    mime = IMAGE_EXT.get(os.path.splitext(path.lower())[1], "image/jpeg")
    with open(path, "rb") as fh:
        data = base64.b64encode(fh.read()).decode("ascii")
    return {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mime, data)}}


# ---- JSON schemas for the model (OpenRouter `tools`) ------------------------
def _tool(name, description, properties=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {},
                       "required": required or [], "additionalProperties": False}}}


def main(argv=None):
    """Run one tool for one case and print its JSON, e.g.
    .venv/bin/python code/tools.py case_34 get_creative --ad ad_13 --images
    """
    import argparse
    import json
    import sys
    p = argparse.ArgumentParser(description="Run one B3 tool for one case (read-only).")
    p.add_argument("case_id")
    p.add_argument("tool", choices=[s["function"]["name"] for s in TOOL_SCHEMAS])
    p.add_argument("--ad", help="ad_id for get_creative")
    p.add_argument("--images", action="store_true", help="get_creative: cut frames / list images")
    p.add_argument("--dataset", default=os.path.join(CODE_DIR, "..", "dataset"))
    args = p.parse_args(argv)
    ds = Dataset(args.dataset)
    try:
        req = {r["case_id"]: r for r in ds.requests()}.get(args.case_id)
        if req is None:
            print("unknown case_id: %s" % args.case_id, file=sys.stderr)
            return 2
        kw = {"ad_id": args.ad, "images": args.images} if args.tool == "get_creative" else {}
        result = Tools(ds, req).call(args.tool, kw)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 1 if "error" in result else 0
    finally:
        ds.close()


TOOL_SCHEMAS = [
    _tool("get_brief", "The campaign brief for this case (markdown)."),
    _tool("get_scopes", "This case's scopes: eligibility, cap, region, audience, language."),
    _tool("get_performance", "Every visible delivery (client, peer, named reference) from "
          "impressions through funnel events to the success event, plus the request's "
          "secondary metric. Funnel rows never count as outcomes."),
    _tool("get_limits", "Ad limits in force at as_of, with full reason text."),
    _tool("get_ab_tests", "Visible A/B comparisons on this case's deliveries, by arm."),
    _tool("get_creative", "Copy, CTA, media and video segments of one ad. Set images=true "
          "only when the question turns on what the image or video shows.",
          {"ad_id": {"type": "string"}, "images": {"type": "boolean"}}, ["ad_id"]),
    _tool("record_question_fact", "Record a value or rule stated in the question (or an "
          "in-force limit reason). The quote must be copied verbatim. For "
          "secondary_bound, value is {failures, unresolved, denominator} as integers. "
          "Record report_counts (value true) only when the question asks for the counts "
          "behind the secondary rate. Tests (D13): test_requested true/false (does the "
          "question ask for a test, experiment or follow-up?); test_price {per_arm_usd, "
          "arms, one_time_usd}; test_date {start_on, sample_per_arm, per_day_per_arm, "
          "review_days, available_per_arm}; test_deadline 'YYYY-MM-DD' (the date the "
          "result is needed). Every number must be written in the quote and sent as a JSON "
          "number (22, not \"22\"). required_wording needs ad_id, value true/false and "
          "applies_to: 'rollout' only when the question makes the wording a condition for "
          "funding today's booking, 'test' when it is for a future test or idea.",
          {"kind": {"type": "string", "enum": list(FACT_KINDS)},
           "value": {"type": ["number", "string", "boolean", "object"]},
           "quote": {"type": "string"}, "ad_id": {"type": "string"},
           "scope_id": {"type": "string"}, "effective_on": {"type": "string"},
           "applies_to": {"type": "string", "enum": ["rollout", "test"]}},
          ["kind", "value", "quote"]),
    _tool("compute_plan", "The code's allocation, metrics and test fields from the records "
          "and the accepted question facts. Copy its numbers into the draft."),
]


if __name__ == "__main__":
    raise SystemExit(main())
