"""B6 done checks (plan.md §4 B6, DECISIONS.md D13): traps T14, T15, N8, N9.

Samples compared here are dev only (case_01, case_636 and the dev split for the
test-request rule). Holdout samples (case_32, case_637) stay unopened until B8;
case_32's arm values below come from plan.md B6 (S03 hand trace of the records).
"""
import csv
import json
import os
import unittest

from tests.helpers import DATASET
from data import Dataset
from evaluate import SPLIT, _comparison_match
from tools import Tools
import comparisons

R13_PRICE = "The agreed media floor is $22 for each arm and the experiment readout setup is $6 once."
R13_TIMING = ("The separate New York test slot is January 28. The agreed media floor is $22 for each "
              "arm and the experiment readout setup is $6 once. Each arm must book 15 distinct "
              "eligible recipients, with 34 available per arm in total and 18 assigned per arm per "
              "day. Allow two days after delivery for fulfillment and eligibility reports.")
PRICE = {"per_arm_usd": 22, "arms": 2, "one_time_usd": 6}
TIMING = {"start_on": "2026-01-28", "sample_per_arm": 15, "per_day_per_arm": 18,
          "review_days": 2, "available_per_arm": 34}


def _samples():
    with open(os.path.join(DATASET, "sample_output.csv"), encoding="utf-8", newline="") as fh:
        return {r["case_id"]: json.loads(r["comparisons_json"]) for r in csv.DictReader(fh)}


class FeasibilityTest(unittest.TestCase):
    """comparisons.test_feasibility(), the function to trace (T15)."""

    def test_case_88_numbers(self):
        out = comparisons.test_feasibility(PRICE, TIMING, "2026-01-31", 17)
        f = out["fields"]
        self.assertEqual((f["estimated_cost_usd"], f["available_for_test_usd"], f["fits_budget"]),
                         (50, 17, False))
        self.assertEqual((f["delivery_days"], f["review_days"], f["result_on"], f["fits_deadline"]),
                         (1, 2, "2026-01-31", True))
        self.assertEqual(out["steps"][0], "cost = 2 x $22 + $6 = $50")

    def test_fee_is_added_and_equal_money_fits(self):
        # without the $6 fee 44 <= 49 would fit; with it 50 > 49 does not
        self.assertFalse(comparisons.test_feasibility(PRICE, None, None, 49)["fields"]["fits_budget"])
        self.assertTrue(comparisons.test_feasibility(PRICE, None, None, 50)["fields"]["fits_budget"])

    def test_part_day_counts_as_full_day(self):  # ceil, not round
        t = dict(TIMING, sample_per_arm=19)  # 19 / 18 = 1.06 -> 2 delivery days
        f = comparisons.test_feasibility(None, t, "2026-01-31", 0)["fields"]
        self.assertEqual((f["delivery_days"], f["result_on"], f["fits_deadline"]),
                         (2, "2026-02-01", False))

    def test_deadline_is_inclusive_and_needs_recipients(self):
        f = comparisons.test_feasibility(None, TIMING, "2026-01-30", 0)["fields"]
        self.assertFalse(f["fits_deadline"])  # result 01-31 is one day late
        short = dict(TIMING, available_per_arm=14)  # 15 needed per arm, 14 available
        self.assertFalse(comparisons.test_feasibility(None, short, "2026-01-31", 0)
                         ["fields"]["fits_deadline"])

    def test_fits_deadline_only_when_a_deadline_is_given(self):
        self.assertNotIn("fits_deadline",
                         comparisons.test_feasibility(PRICE, TIMING, None, 17)["fields"])
        self.assertIsNone(comparisons.test_feasibility(PRICE, None, "2026-01-31", 17)
                          ["fields"]["fits_deadline"])

    def test_numbers_must_be_written_in_the_quote(self):  # N9
        check = comparisons.check_test_fact
        self.assertIsNone(check("test_price", PRICE, R13_PRICE))
        self.assertIn("per_arm_usd", check("test_price", dict(PRICE, per_arm_usd=23), R13_PRICE))
        self.assertIsNone(check("test_date", TIMING, R13_TIMING))  # "two days" -> 2
        self.assertIn("start_on", check("test_date", dict(TIMING, start_on="2026-01-29"),
                                        R13_TIMING))
        self.assertIsNone(check("test_deadline", "2026-01-31", "the January 31 result deadline"))
        self.assertIsNotNone(check("test_deadline", "2026-01-30", "the January 31 result deadline"))


class RequestRuleTest(unittest.TestCase):
    """D13: a proposed row only when the question asks for a test."""

    def test_dev_samples_agree(self):
        ds = Dataset(DATASET)
        try:
            req = {r["case_id"]: r for r in ds.requests()}
        finally:
            ds.close()
        samples = _samples()
        for case_id in SPLIT["dev"]:
            want = any(c["status"] == "proposed" for c in samples[case_id])
            self.assertEqual(comparisons.asks_for_test(req[case_id]["question"]), want, case_id)

    def test_test_words_that_are_not_a_test(self):
        for q in ("Then stress-test its reviewed return rate.",
                  "Credit the checkout in test mode.", "completed test-mode checkouts",
                  "For each cohort, test whether a second error would still meet the limit."):
            self.assertFalse(comparisons.asks_for_test(q), q)
        self.assertTrue(comparisons.asks_for_test("Draft a controlled test of the sentence."))

    def test_model_fact_overrides_keywords(self):
        facts = [{"kind": "test_requested", "value": False}]
        self.assertFalse(comparisons.asks_for_test("Propose a follow-up test.", facts))


class CaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}
        cls.samples = _samples()

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def plan(self, case_id, facts=()):
        t = Tools(self.ds, self.req[case_id])
        for f in facts:
            res = t.record_question_fact(**f)
            self.assertTrue(res["accepted"], res)
        return t.compute_plan()

    def ikea_facts(self, deadline_quote):
        return [{"kind": "test_price", "value": PRICE, "quote": R13_PRICE},
                {"kind": "test_date", "value": TIMING, "quote": R13_TIMING},
                {"kind": "test_deadline", "value": "2026-01-31", "quote": deadline_quote}]

    def test_case_01_matches_sample(self):
        p = self.plan("case_01")
        want = self.samples["case_01"]
        self.assertEqual([c["status"] for c in p["comparisons"]], ["analyzed", "proposed"])
        for exp, act in zip(want, p["comparisons"]):
            self.assertTrue(_comparison_match(exp, act), (exp, act))
        got = p["comparisons"][0]
        self.assertEqual((got["comparison_id"], got["arms"]), ("ab-test_01", ["arm_01", "arm_02"]))
        f = got["finding"]
        for part in ("arm_01 (ad_13, delivery_01): $6.00", "12% (3/25) misses the <= 10% limit",
                     "arm_02 (ad_12, delivery_02): $9.00", "4% (1/25) meets the <= 10% limit",
                     "books $55"):
            self.assertIn(part, f)
        self.assertEqual(got["varied"], ["The attachment changed from video to text only"])
        self.assertIn("CTA label", got["held_fixed"])
        self.assertIsNone(p["rationale_sentence"])  # the question asks, so the row says it

    def test_case_636_matches_sample(self):
        p = self.plan("case_636", [{"kind": "test_price", "value": {"per_arm_usd": 25},
                                    "quote": "reserve an experiment at $25 of media for each arm"}])
        prop = [c for c in p["comparisons"] if c["status"] == "proposed"]
        self.assertEqual(len(prop), 1)
        self.assertTrue(_comparison_match(self.samples["case_636"][0], prop[0]))
        self.assertEqual((prop[0]["estimated_cost_usd"], prop[0]["available_for_test_usd"],
                          prop[0]["fits_budget"]), (50, 60, True))

    def test_case_88_does_not_fit_budget_but_is_still_proposed(self):  # T15, D13
        before = self.plan("case_88")
        p = self.plan("case_88", self.ikea_facts("the January 31 result deadline"))
        prop = p["comparisons"][-1]
        self.assertEqual(prop["status"], "proposed")
        self.assertEqual((prop["estimated_cost_usd"], prop["available_for_test_usd"],
                          prop["fits_budget"], prop["fits_deadline"]), (50, 17, False, True))
        self.assertEqual(p["comparison_basis"]["proposed_refs"], ["ad-limit_13"])
        # the test never touches the rollout
        self.assertEqual(p["allocations"], before["allocations"])
        self.assertEqual(p["unallocated_budget_usd"], 17)

    def test_case_50_fits(self):
        p = self.plan("case_50", self.ikea_facts("whether both arms can report by January 31"))
        prop = p["comparisons"][-1]
        self.assertEqual((prop["estimated_cost_usd"], prop["available_for_test_usd"],
                          prop["fits_budget"], prop["fits_deadline"], prop["result_on"]),
                         (50, 51, True, True, "2026-01-31"))

    def test_pooled_arm_n8(self):  # case_58 ab-test_58 arm_02 = delivery_698 + delivery_699
        p = self.plan("case_58")
        arm = p["comparison_basis"]["analyzed"][0]["arms"][1]
        self.assertEqual(arm["delivery_ids"], ["delivery_698", "delivery_699"])
        self.assertTrue(arm["pooled"])
        self.assertEqual(arm["primary"]["status"], "pending")  # outcome-report_5213, D4
        self.assertEqual((arm["secondary"]["numerator"], arm["secondary"]["denominator"]),
                         (50, 570))

    def test_out_of_cohort_delivery_is_left_out(self):  # case_52 scope_193
        p = self.plan("case_52")
        arm = p["comparison_basis"]["analyzed"][0]["arms"][1]
        self.assertEqual(arm["delivery_ids"], ["delivery_622"])
        self.assertEqual([x["delivery_id"] for x in arm["excluded"]], ["delivery_623"])
        self.assertEqual((arm["spend_usd"], arm["qualifying_outcomes"]), (211.32, 24))

    def test_two_changes_get_no_single_credit(self):  # T14
        p = self.plan("case_32")  # record values only; the case_32 sample stays closed
        a = p["comparison_basis"]["analyzed"][0]
        self.assertEqual(a["comparison_id"], "ab-test_32")
        self.assertEqual(a["elements_changed"], 2)
        self.assertEqual([(r["qualifying_outcomes"], r["primary"]["value"], r["secondary"]["value"])
                          for r in a["arms"]], [(18, 2.0, 2.0), (12, 3.0, 3.0)])
        self.assertIn("no single element gets the credit", p["comparisons"][0]["finding"])
        p438 = self.plan("case_438")
        self.assertEqual(len(p438["comparisons"][0]["varied"]), 2)  # opening line + CTA

    def test_rationale_sentence_when_not_asked(self):  # D13 addition
        p26 = self.plan("case_26")  # question asks for no test
        self.assertEqual([c for c in p26["comparisons"] if c["status"] == "proposed"], [])
        self.assertIn("ad_118 in scope_70", p26["rationale_sentence"])
        self.assertIn("test it against the funded ad", p26["rationale_sentence"])  # ad_117 funded
        self.assertIsNone(self.plan("case_12")["rationale_sentence"])  # pending ad_52 cannot win

    def test_rationale_sentence_when_nothing_is_funded(self):  # case_13: [] and $200
        p = self.plan("case_13")
        self.assertEqual((p["allocations"], p["unallocated_budget_usd"]), ([], 200))
        self.assertEqual(p["rationale_sentence"],
                         "More evidence could change this plan: ad_56 in scope_105 has its "
                         "qualified demo no show rate pending until 2026-01-20, so revisit it "
                         "once it settles and fund it only if it meets the <= 15% limit.")
        self.assertNotIn("funded ad", p["rationale_sentence"])

    def test_every_dev_proposal_names_both_metrics(self):
        for case_id in SPLIT["dev"]:
            r = self.req[case_id]
            for c in self.plan(case_id)["comparisons"]:
                if c["status"] == "proposed":
                    rule = c["decision_rule"]
                    self.assertIn(r["success_event"].replace("_", " "), rule, case_id)
                    self.assertIn(r["secondary_metric"].replace("_", " "), rule, case_id)
                    self.assertIn("%g%%" % r["secondary_limit_pct"], rule, case_id)


if __name__ == "__main__":
    unittest.main()
