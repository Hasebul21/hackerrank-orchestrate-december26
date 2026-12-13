"""B8 evaluator: evaluate.review_case() on code-only rows, then on rows broken one hard rule
at a time (D15: hard rule -> FAIL; soft finding, retry or fallback -> WARN). Plus the
hand checks, the usage report and the resumable worker run in main.py. No network."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from tests.helpers import DATASET
from data import Dataset
from tools import Tools
import agent
import evaluate
import main
import writer

TOOLS_ALL = ["get_brief", "get_scopes", "get_performance", "get_limits", "get_ab_tests",
             "compute_plan", "submit_draft"]


def good_trace(retries=0, fallback=False):
    return {"tool_calls": [{"name": n} for n in TOOLS_ALL],
            "verifier": [{"attempt": i + 1, "errors": []} for i in range(retries + 1)],
            "fallback": fallback, "fallback_reason": "verifier rejected 2 drafts" if fallback else None,
            "question_facts": []}


class ReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.raw = evaluate.Raw(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()
        cls.raw.close()

    def row(self, case_id, edit=None, rationale=None):
        """The code-only row as CSV cells; `edit` changes the parsed dict first."""
        req = self.req[case_id]
        r = agent.code_row(req, Tools(self.ds, req).compute_plan())
        if case_id == "case_50":
            # The code-only row has no question facts, so its test is unpriced; the agent's facts
            # price it from ad-limit_10 (R6). Same fields as case_50 in output.csv.
            for c in r["comparisons_json"]:
                if c.get("status") == "proposed":
                    c.update({"estimated_cost_usd": 50, "available_for_test_usd": r["unallocated_budget_usd"],
                              "fits_budget": True, "fits_deadline": True})
        if rationale is not None:
            r["rationale"] = rationale
        if edit:
            edit(r)
        return {c: writer.compact(r[c]) if c in writer.JSON_COLUMNS else str(r[c])
                for c in writer.HEADER}

    def review(self, case_id, row, trace=None):
        return evaluate.review_case(self.raw, self.req[case_id], row, trace or good_trace())

    def failed(self, result):
        return sorted(n.split()[0] for (n, lvl, ok, _) in result["checks"]
                      if not ok and lvl == evaluate.FAIL)

    def warned(self, result):
        return sorted(n.split()[0] for (n, lvl, ok, _) in result["checks"]
                      if not ok and lvl == evaluate.WARN)

    # ---- clean rows -------------------------------------------------------------
    def test_case_50_code_row_passes(self):
        res = self.review("case_50", self.row(
            "case_50", rationale="Fund both. A higher ad_01 limit would change the plan."))
        self.assertEqual(res["verdict"], "PASS", res["checks"])
        self.assertIn("ad-limit_10", res["evidence"])  # the $47 limit in force (T2, N1)
        self.assertNotIn("ad-limit_11", res["evidence"])

    def test_no_change_sentence_is_only_a_warning(self):
        res = self.review("case_50", self.row("case_50", rationale="Fund both."))
        self.assertEqual((res["verdict"], self.warned(res)), ("WARN", ["D6"]))

    # ---- hard rules: each break is a FAIL --------------------------------------------
    def test_over_the_ad_limit_in_force_fails(self):
        def edit(r):  # $48 > ad-limit_10's $47; ad-limit_11 ($42) is after as_of
            r["allocations_json"][0]["allocation_usd"] = 48
            r["unallocated_budget_usd"] = 50
        res = self.review("case_50", self.row("case_50", edit))
        self.assertEqual(self.failed(res), ["D4"])
        self.assertIn("ad-limit_10 $47", res["reason"])

    def test_record_from_after_as_of_fails(self):
        def edit(r):
            r["evidence_refs_json"].append({"source_id": "ad-limit_11", "detail": "$42 cap"})
        res = self.review("case_50", self.row("case_50", edit))
        self.assertEqual(self.failed(res), ["E1"])
        self.assertIn("ad-limit_11", res["reason"])

    def test_record_of_another_case_fails(self):
        res = self.review("case_50", self.row("case_50", rationale="As outcome-report_02 shows."))
        self.assertEqual(self.failed(res), ["E2"])

    def test_own_campaign_brief_may_be_cited_but_not_another(self):
        own = self.req["case_50"]["campaign_id"]

        def cite(cid):
            def edit(r):
                r["evidence_refs_json"].append({"source_id": cid, "detail": "brief"})
            return edit
        self.assertEqual(self.failed(self.review("case_50", self.row("case_50", cite(own)))), [])
        other = "campaign_99" if own != "campaign_99" else "campaign_98"
        self.assertEqual(self.failed(self.review("case_50", self.row("case_50", cite(other)))),
                         ["E2"])

    def test_ineligible_scope_fails(self):
        def edit(r):
            r["allocations_json"][0]["scope"]["scope_id"] = "scope_330"
        res = self.review("case_38", self.row("case_38", edit))
        self.assertIn("D2", self.failed(res))
        self.assertIn("scope_330 is not eligible", res["reason"])

    def test_scope_cap_fails(self):
        def edit(r):  # scope_656 (Texas) cap $35
            for a in r["allocations_json"]:
                if a["scope"]["scope_id"] == "scope_656":
                    a["allocation_usd"] = 40
            r["unallocated_budget_usd"] -= 5
        res = self.review("case_37", self.row("case_37", edit))
        self.assertEqual(self.failed(res), ["D3"])

    def test_zero_ad_limit_blocks(self):
        def edit(r):  # ad-limit_138: $0 for ad_135 in scope_674 (ad-limit_139 not in force)
            r["allocations_json"].append({"ad_variant_id": "ad_135",
                                          "scope": {"scope_id": "scope_674"}, "allocation_usd": 20})
            r["unallocated_budget_usd"] -= 20
        res = self.review("case_62", self.row("case_62", edit))
        self.assertIn("D4", self.failed(res))
        self.assertIn("ad-limit_138 blocks ad_135", res["reason"])

    def test_pending_ad_funded_fails(self):
        def edit(r):  # ad_184 in scope_241: outcome reports pending (T6, D4)
            r["allocations_json"] = [{"ad_variant_id": "ad_184", "scope": {"scope_id": "scope_241"},
                                      "allocation_usd": 120}]
        res = self.review("case_58", self.row("case_58", edit))
        self.assertEqual(self.failed(res), ["D5"])
        self.assertIn("primary result is pending", res["reason"])

    def test_ge_limit_failing_ad_funded_fails(self):
        def edit(r):  # case_76: ad_21 at 83.33% fails ">= 88" (T9)
            r["allocations_json"][0]["ad_variant_id"] = "ad_21"
        res = self.review("case_76", self.row("case_76", edit))
        self.assertEqual(self.failed(res), ["D5"])
        self.assertIn(">= 88", res["reason"])

    def test_question_bound_projected_passes_but_pending_fails(self):
        def fund_191(status):
            def edit(r):
                r["allocations_json"] = [{"ad_variant_id": "ad_191",
                                          "scope": {"scope_id": "scope_1462"}, "allocation_usd": 140}]
                for m in r["decision_metrics_json"]:
                    if m["ad_variant_id"] == "ad_191":
                        m["secondary"].update(status=status, value=2 if status == "projected" else None,
                                              meets_limit=True if status == "projected" else None)
            return edit
        ok = self.review("case_642", self.row("case_642", fund_191("projected")))
        self.assertNotIn("D5", self.failed(ok))  # D4: a question worst case that meets the limit
        bad = self.review("case_642", self.row("case_642", fund_191("pending")))
        self.assertIn("D5", self.failed(bad))

    def test_budget_balance_fails(self):
        def edit(r):
            r["unallocated_budget_usd"] = 0
        res = self.review("case_50", self.row("case_50", edit))
        self.assertEqual(self.failed(res), ["D1"])

    def test_missing_row_fails(self):
        res = evaluate.review_case(self.raw, self.req["case_50"], None, None)
        self.assertEqual(res["verdict"], "FAIL")

    # ---- soft findings: WARN, never FAIL ----------------------------------------------
    def test_wrong_metric_value_is_a_warning(self):
        def edit(r):
            r["decision_metrics_json"][0]["primary"]["value"] += 1
        res = self.review("case_50", self.row(
            "case_50", edit, rationale="A higher limit would change the plan."))
        self.assertEqual((res["verdict"], self.failed(res), self.warned(res)), ("WARN", [], ["R1"]))

    def test_retry_and_fallback_are_warnings(self):
        row = self.row("case_50", rationale="A higher limit would change the plan.")
        self.assertEqual(self.review("case_50", row, good_trace(retries=1))["verdict"], "WARN")
        res = self.review("case_50", row, good_trace(fallback=True))
        self.assertEqual((res["verdict"], self.warned(res)), ("WARN", ["V1"]))

    # ---- D20 soft re-checks: the good row passes the check, the broken row is a WARN ----
    def status(self, res, check_id):
        """None when the check did not apply, else (ok, level)."""
        hit = [(ok, lvl) for (n, lvl, ok, _) in res["checks"] if n.split()[0] == check_id]
        return hit[0] if hit else None

    def pair(self, case_id, good, bad, check_id, trace=None):
        res_good = self.review(case_id, self.row(case_id, good), trace)
        res_bad = self.review(case_id, self.row(case_id, bad), trace)
        self.assertEqual(self.status(res_good, check_id), (True, evaluate.WARN), res_good["checks"])
        self.assertEqual(self.status(res_bad, check_id), (False, evaluate.WARN), res_bad["checks"])
        self.assertEqual(self.failed(res_bad), self.failed(res_good))  # never a FAIL
        return res_bad

    @staticmethod
    def creative(ad, element, reference):
        def edit(r):
            r["creative_recommendations_json"] = [
                {"ad_variant_id": ad, "element": element, "proposed_change": "keep", "reference": reference}]
        return edit

    def test_r3_quoted_copy_must_be_the_ads_copy(self):
        res = self.pair("case_85",
                        self.creative("ad_97", "caption opening line", "Looking for early-access drops?"),
                        self.creative("ad_97", "caption opening line", "Order the drop in the PUMA app."),
                        "R3")
        self.assertIn("Order the drop", res["reason"])
        # an image description or a headline is not a copy quote: R3 does not apply
        for el, ref in (("image", "Image detail: 'Order the drop'"), ("headline", "Order the drop")):
            res = self.review("case_85", self.row("case_85", self.creative("ad_97", el, ref)))
            self.assertIsNone(self.status(res, "R3"))

    def test_r4_window_bounds_within_50_ms_of_a_segment_bound(self):
        # ad_195 segments: 0-1667, 1667-3700, 3700-5200 ms
        self.pair("case_456",
                  self.creative("ad_195", "video opening", u"00:01.7–00:03.7 (Quick Share label)"),
                  self.creative("ad_195", "video opening", u"00:01.9–00:03.7 (Quick Share label)"),
                  "R4")
        # a frame still is not a window bound: R4 does not apply
        res = self.review("case_456", self.row("case_456", self.creative(
            "ad_195", "video opening", "frame at 00:02.3 shows the label")))
        self.assertIsNone(self.status(res, "R4"))

    def test_r5_analyzed_finding_matches_the_raw_arms(self):
        def finding(text):
            def edit(r):
                r["comparisons_json"] = [{
                    "status": "analyzed", "comparison_id": "ab-test_219", "arms": ["arm_01", "arm_02"],
                    "varied": ["caption"], "held_fixed": ["audience"], "finding": text}]
            return edit
        arm1 = "arm_01: $8.46 per order, $880.16 spend, 104 outcomes; uninstall rate 8.73% (88/1008). "
        # arm_02 in the cohort scope only (delivery_540; the refill delivery_541 left out, N8)
        good = finding(arm1 + "arm_02: $11.00 per order, $528.08 spend, 48 outcomes; 8.0% (32/400).")
        bad = finding(arm1 + "arm_02: $9.99 per order, $528.08 spend, 50 outcomes; 7.5% (30/400).")
        res = self.pair("case_219", good, bad, "R5")
        self.assertIn("arm_02", res["reason"])

    def test_r6_record_priced_test_needs_cost_and_deadline_fields(self):
        # case_433: slot prices are in ad-limit_697/698, the result date is in the question
        def proposed(extra):
            def edit(r):
                c = {"status": "proposed", "comparison_id": None, "arms": ["a", "b"], "varied": ["line"],
                     "held_fixed": ["audience"], "decision_rule": "Switch if failures stay at or below 8%."}
                c.update(extra(r))
                r["comparisons_json"] = [c]
            return edit
        good = proposed(lambda r: {"estimated_cost_usd": 22, "fits_budget": True, "fits_deadline": True,
                                   "available_for_test_usd": r["unallocated_budget_usd"]})
        bad = proposed(lambda r: {"fits_deadline": None})
        res = self.pair("case_433", good, bad, "R6")
        self.assertIn("ad-limit_", res["reason"])
        self.assertIn("fits_deadline is null", res["reason"])

    def test_r7_playback_window_question_needs_bounds(self):
        # case_126 asks for "the portion that actually ran" and has segment reports
        def no_window(r):
            r["creative_recommendations_json"] = []
            r["rationale"] = "Fund the eligible edit. A new readout would change the plan."
        def window(r):
            no_window(r)
            r["rationale"] += " The played window is 00:00-00:03.0."
        self.pair("case_126", window, no_window, "R7")

    # ---- hand checks and the report --------------------------------------------------
    def test_hand_check(self):
        spec = [s for c, _, s in evaluate.HAND_CHECKS if c == "case_50"][0]
        self.assertEqual(evaluate.hand_check(self.row("case_50"), spec)[0], True)

        def edit(r):
            r["allocations_json"][0]["allocation_usd"] = 42
            r["unallocated_budget_usd"] = 56
        ok, detail = evaluate.hand_check(self.row("case_50", edit), spec)
        self.assertFalse(ok)
        self.assertIn("want $47", detail)

    def test_evaluation_md_has_one_verdict_per_case(self):
        rows = [self.review("case_50", self.row("case_50")),
                self.review("case_38", self.row("case_38"))]
        md = evaluate.evaluation_md(rows, (2, []), [], None, "t")
        self.assertEqual(sum(1 for l in md.splitlines() if l.startswith("| case_")), 2)
        self.assertIn("0 FAIL", md)


class UsageAndWorkersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_usage_report_totals_and_per_request(self):
        ledger = os.path.join(self.tmp, "l.jsonl")
        with open(ledger, "w") as fh:
            for case, pt, ct, cached in (("case_1", 1000, 100, 800), ("case_2", 3000, 300, 0)):
                fh.write(json.dumps({"purpose": "agent run r1", "case_id": case, "ok": True,
                                     "model": "m/x", "prompt_tokens": pt, "completion_tokens": ct,
                                     "cached_tokens": cached, "cost_usd": 0.01}) + "\n")
            fh.write(json.dumps({"purpose": "agent run other", "prompt_tokens": 9}) + "\n")
        per = evaluate.usage(ledger, "agent run r1")
        md = evaluate.usage_report_md(per, "r1", 2)
        self.assertIn("| OpenRouter | `m/x` | 2 | 0 | 4000 | 800 | 0 | 400 | 4400 | $0.0200 |", md)
        self.assertIn("| Total tokens per request | 2200 |", md)
        self.assertIn("| Estimated cost per request | $0.0100 |", md)

    def test_workers_save_each_case_and_resume(self):
        ds = Dataset(DATASET)
        reqs = {r["case_id"]: r for r in ds.requests()}
        chosen = [reqs[c] for c in ("case_50", "case_38", "case_62")]
        plans = {c["case_id"]: agent.code_row(c, Tools(ds, c).compute_plan()) for c in chosen}
        ds.close()
        ran = []

        def fake_run_case(dset, request, trace_dir=None, purpose=None):
            ran.append(request["case_id"])
            t = {"calls": [], "tokens": {"prompt": 1, "completion": 1}, "cost_usd": 0.0,
                 "seconds": 0.0, "verifier": [], "fallback": False, "fallback_reason": None}
            return {"row": plans[request["case_id"]], "trace": t}

        out = os.path.join(self.tmp, "out.csv")
        args = mock.Mock(run_id="t1", runs_dir=self.tmp, traces=self.tmp, workers=3, out=out)
        # a saved case from an earlier, crashed run is not run again
        os.makedirs(os.path.join(self.tmp, "t1"))
        with open(os.path.join(self.tmp, "t1", "case_38.json"), "w") as fh:
            json.dump({"case_id": "case_38", "row": plans["case_38"]}, fh)
        with mock.patch.object(agent, "run_case", fake_run_case), \
                mock.patch.object(agent, "ledger_summary", lambda *a: {
                    k: 0 for k in ("calls", "failed_calls", "prompt_tokens", "cached_tokens",
                                   "cache_write_tokens", "completion_tokens", "cost_usd",
                                   "openrouter_cost_usd")}):
            self.assertEqual(main.run_agent(DATASET, chosen, args), 0)
        self.assertEqual(sorted(ran), ["case_50", "case_62"])
        with open(out, encoding="utf-8") as fh:
            ids = [l.split(",", 1)[0] for l in fh.read().splitlines()[1:]]
        self.assertEqual(ids, ["case_50", "case_38", "case_62"])  # input order


if __name__ == "__main__":
    unittest.main()
