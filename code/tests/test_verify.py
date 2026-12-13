"""verify.verify_draft: each rule rejects its trap and names the rule (plan.md B7)."""
import csv
import json
import os
import unittest

from tests.helpers import DATASET
from data import Dataset
from tools import Tools
import verify

CHANGE = " A cheaper passing Seattle ad would change the plan."


def sample_draft(case_id):
    with open(os.path.join(DATASET, "sample_output.csv"), newline="", encoding="utf-8") as fh:
        row = {r["case_id"]: r for r in csv.DictReader(fh)}[case_id]
    return {"creative_recommendations": json.loads(row["creative_recommendations_json"]),
            "comparisons": json.loads(row["comparisons_json"]),
            "evidence_refs": json.loads(row["evidence_refs_json"]),
            "rationale": row["rationale"]}


def rules(errors):
    return sorted(set(e.split()[0] for e in errors))


class VerifyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def check(self, case_id, draft):
        tools = Tools(self.ds, self.req[case_id])
        return verify.verify_draft(draft, tools.compute_plan(), tools)

    def case_01(self):
        d = sample_draft("case_01")
        d["rationale"] += CHANGE
        return d

    def test_sample_text_passes(self):
        # The worked case_01 text (plus the what-would-change sentence) is accepted:
        # its IDs are visible, its numbers are record values, its timestamp is on
        # video-segment_02's bounds.
        self.assertEqual(self.check("case_01", self.case_01()), [])

    def test_r1_report_after_as_of(self):
        # T2: secondary-report_05 (0/28) is reported 2026-06-08, after as_of 2026-06-05.
        d = self.case_01()
        d["evidence_refs"].append({"source_id": "secondary-report_05",
                                   "detail": "Seattle text had 0 uninstalls"})
        self.assertEqual(rules(self.check("case_01", d)), ["R1"])
        d = self.case_01()
        d["rationale"] += " secondary-report_05 settles it."
        self.assertEqual(rules(self.check("case_01", d)), ["R1"])

    def test_r2_number_not_in_records(self):
        d = self.case_01()
        d["rationale"] += " Seattle video costs $7.25 per order."
        errors = self.check("case_01", d)
        self.assertEqual(rules(errors), ["R2"])
        self.assertIn("7.25", errors[0])
        d = self.case_01()
        d["rationale"] += " Seattle video costs $6.00 per order at 3.3% uninstalls."  # 1/30
        self.assertEqual(self.check("case_01", d), [])

    def test_t2_unallocated_needs_what_would_change(self):
        d = sample_draft("case_01")  # $15 unallocated, no such sentence
        errors = self.check("case_01", d)
        self.assertEqual(rules(errors), ["T2"])
        self.assertIn("$15 unallocated", errors[0])

    def test_t1_d13_sentence_required(self):
        d = sample_draft("case_19")
        self.assertIn("T1", rules(self.check("case_19", d)))
        tools = Tools(self.ds, self.req["case_19"])
        plan = tools.compute_plan()
        d["rationale"] += " " + plan["rationale_sentence"]
        self.assertEqual(verify.verify_draft(d, plan, tools), [])

    def test_t4_missing_value_sentence_required(self):  # S11
        tools = Tools(self.ds, self.req["case_01"])
        plan = tools.compute_plan()
        ad = plan["decision_metrics"][0]["ad_variant_id"]
        plan["missing_value_sentence"] = ("The per-unit value the question gives for %s was "
                                          "not applied, so its net value cannot be computed and "
                                          "it is not funded." % ad)
        d = self.case_01()
        self.assertEqual(rules(verify.verify_draft(d, plan, tools)), ["T4"])
        d["rationale"] += " " + plan["missing_value_sentence"]
        self.assertEqual(verify.verify_draft(d, plan, tools), [])

    def test_t3_long_rationale(self):
        d = self.case_01()
        d["rationale"] += " Keep it." * 8
        self.assertEqual(rules(self.check("case_01", d)), ["T3"])

    def test_c3_timestamp_on_segment_bounds(self):
        # case_34 ad_13 segments: 0-3000, 3000-4000, 4000-7800, 7800-10005 ms.
        base = {"comparisons": [], "evidence_refs": [], "rationale": "Hold the rollout.",
                "creative_recommendations": [{
                    "ad_variant_id": "ad_13", "element": "opening shot",
                    "proposed_change": "Open on the pickup-time selector.",
                    "reference": "00:04–00:07.8", "source_id": "video-segment_473",
                    "reason": "29 CTA clicks from 549 starts, 5.28 per 100."}]}
        d = json.loads(json.dumps(base))
        tools = Tools(self.ds, self.req["case_34"])
        plan = tools.compute_plan()
        d["comparisons"] = [dict(plan["comparisons"][0], decision_rule="Switch if cost per "
                                 "order falls and uninstalls stay at or below 10%.")]
        self.assertEqual(verify.verify_draft(d, plan, tools), [])
        d["creative_recommendations"][0]["reference"] = "00:05–00:07"
        self.assertEqual(rules(verify.verify_draft(d, plan, tools)), ["C3"])
        d["creative_recommendations"][0]["reference"] = "00:00–00:04"  # spans 443 + 444
        self.assertEqual(verify.verify_draft(d, plan, tools), [])

    def test_k3_decision_rule_names_limit(self):
        tools = Tools(self.ds, self.req["case_34"])
        plan = tools.compute_plan()
        d = {"creative_recommendations": [], "evidence_refs": [], "rationale": "Hold.",
             "comparisons": [{"status": "proposed", "comparison_id": None,
                              "decision_rule": "Switch if orders get cheaper."}]}
        self.assertEqual(rules(verify.verify_draft(d, plan, tools)), ["K3"])

    def test_k1_no_new_comparison_rows(self):
        d = self.case_01()
        d["comparisons"].append({"status": "analyzed", "comparison_id": "ab-test_99",
                                 "varied": ["x"], "held_fixed": [], "arms": []})
        self.assertIn("K1", rules(self.check("case_01", d)))
        d = sample_draft("case_19")  # the question asks for no test (D13)
        tools = Tools(self.ds, self.req["case_19"])
        plan = tools.compute_plan()
        d["rationale"] += " " + plan["rationale_sentence"]
        d["comparisons"] = [{"status": "proposed", "comparison_id": None, "arms": ["a", "b"],
                             "varied": ["x"], "held_fixed": ["y"],
                             "decision_rule": "Switch if substitutions stay at or below 7%."}]
        self.assertEqual(rules(verify.verify_draft(d, plan, tools)), ["K1"])

    def test_k2_two_changed_elements(self):
        # T14: ab-test_438 changed the opening line and the CTA.
        tools = Tools(self.ds, self.req["case_438"])
        plan = tools.compute_plan()
        d = {"creative_recommendations": [], "evidence_refs": [],
             "rationale": "Keep the plan; a cheaper passing ad would change the plan.",
             "comparisons": [{"status": "analyzed", "comparison_id": "ab-test_438",
                              "varied": ["opening line"]}]}
        if plan.get("rationale_sentence"):
            d["rationale"] += " " + plan["rationale_sentence"]
        self.assertEqual(rules(verify.verify_draft(d, plan, tools)), ["K2"])
        d["comparisons"][0]["varied"] = ["opening line", "CTA"]
        self.assertEqual(verify.verify_draft(d, plan, tools), [])

    def test_c1_peer_ad_is_not_the_edited_ad(self):
        # T11: case_68's peer ad_95 is an idea, not a client ad to edit.
        tools = Tools(self.ds, self.req["case_68"])
        plan = tools.compute_plan()
        d = {"comparisons": [], "evidence_refs": [], "rationale": "x would change the plan.",
             "creative_recommendations": [{"ad_variant_id": "ad_95", "element": "offer line",
                                           "proposed_change": "Lead with the discount."}]}
        self.assertIn("C1", rules(verify.verify_draft(d, plan, tools)))

    def test_c2_c4_missing_and_quoted_copy(self):
        # T7: ad_116 (campaign_24, case_124) has no copy and no CTA.
        tools = Tools(self.ds, self.req["case_124"])
        plan = tools.compute_plan()
        d = {"comparisons": [], "evidence_refs": [], "rationale": "x would change the plan.",
             "creative_recommendations": [{"ad_variant_id": "ad_116", "element": "headline",
                                           "proposed_change": "Shorten the headline."}]}
        self.assertIn("C2", rules(verify.verify_draft(d, plan, tools)))
        # T18: a quoted line must be in that ad's copy or CTA (case_01 ad_13).
        d = self.case_01()
        d["creative_recommendations"][0]["reference"] = "“Skip the line today”"
        self.assertEqual(rules(self.check("case_01", d)), ["C4"])
        d["creative_recommendations"][0]["reference"] = "“On a tight break?”"
        self.assertEqual(self.check("case_01", d), [])

    def test_s1_schema(self):
        self.assertEqual(rules(self.check("case_01", {"rationale": 3})), ["S1"])

    def test_numbers_in_strips_ids_dates_and_timestamps(self):
        text = "ad_13 in scope_29 on Jun 8 and 2026-06-05 at 00:03–00:04 costs $1,234.50"
        self.assertEqual(verify.numbers_in(text), [1234.5])


if __name__ == "__main__":
    unittest.main()
