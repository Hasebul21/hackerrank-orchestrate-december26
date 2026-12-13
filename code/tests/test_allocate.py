"""B5 done checks (plan.md §4 B5): DECISIONS.md D3, D4, D6, D12; traps T2, T5a-c, T19, N1, N5, N12.

Only dev samples are compared here. Holdout stays unopened until B8 (D12 note).
"""
import csv
import json
import os
import unittest

from tests.helpers import DATASET
from data import Dataset
from evaluate import SPLIT
from tools import Tools
import allocate

B642 = "The audit handoff records 0 misroutes among the 98 adjudicated checkouts"
B643 = "The audit handoff records 1 misroutes among the 98 adjudicated checkouts"
WORDING_599 = "calendar-first text proof with no checklist"


def _pairs(allocations):
    return sorted((a["ad_variant_id"], a["scope"]["scope_id"], a["allocation_usd"])
                  for a in allocations)


class AllocateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def plan(self, case_id, facts=()):
        t = Tools(self.ds, self.req[case_id])
        for f in facts:
            res = t.record_question_fact(**f)
            self.assertTrue(res["accepted"], res)
        return t.compute_plan()

    def steps(self, plan):
        """Bookings that got money, in booking order ($0 skips left out)."""
        return [(s["ad_variant_id"], s["scope_id"], s["usd"], s["stopped_by"])
                for s in plan["booking_steps"] if s["usd"]]

    # ---- pure booking ----------------------------------------------------------
    def test_book_spills_to_next_ad_when_limit_binds(self):  # D12
        lim = {"limit_id": "ad-limit_x", "max_spend_usd": 25.0}
        ranked = [{"ad_variant_id": "ad_1", "scope_id": "s_a", "limit": lim},
                  {"ad_variant_id": "ad_1", "scope_id": "s_b", "limit": None},
                  {"ad_variant_id": "ad_2", "scope_id": "s_a", "limit": None}]
        out = allocate.book(ranked, {"s_a": 105.0, "s_b": 87.0}, 162.0)
        self.assertEqual([(s["usd"], s["stopped_by"]) for s in out["steps"]],
                         [(25, "ad limit ad-limit_x"), (87, "scope cap s_b"), (50, "budget")])
        self.assertEqual(out["unallocated_budget_usd"], 0)

    def test_book_null_cap_cents_and_single(self):  # N5, D6
        ranked = [{"ad_variant_id": "ad_1", "scope_id": "s", "limit": None},
                  {"ad_variant_id": "ad_2", "scope_id": "s", "limit": None}]
        out = allocate.book(ranked, {"s": None}, 100.1)
        self.assertEqual(_pairs(out["allocations"]), [("ad_1", "s", 100.1)])
        self.assertEqual(out["unallocated_budget_usd"], 0)
        out = allocate.book(ranked, {"s": 30.0}, 100.0, single=True)
        self.assertEqual(_pairs(out["allocations"]), [("ad_1", "s", 30)])
        self.assertEqual(out["unallocated_budget_usd"], 70)

    # ---- dev samples -----------------------------------------------------------
    def test_all_dev_allocations_match(self):
        with open(os.path.join(DATASET, "sample_output.csv"), newline="", encoding="utf-8") as fh:
            samples = {r["case_id"]: r for r in csv.DictReader(fh)}
        self.assertEqual(len(SPLIT["dev"]), 28)
        for case_id in SPLIT["dev"]:
            plan = self.plan(case_id)
            want = samples[case_id]
            self.assertEqual(_pairs(plan["allocations"]),
                             _pairs(json.loads(want["allocations_json"])), case_id)
            self.assertAlmostEqual(plan["unallocated_budget_usd"],
                                   float(want["unallocated_budget_usd"]), places=2, msg=case_id)

    def test_case_01_two_scopes_and_why(self):
        p = self.plan("case_01")
        self.assertEqual(self.steps(p), [("ad_13", "scope_29", 110, "scope cap scope_29"),
                                         ("ad_12", "scope_110", 55, "ad limit ad-limit_01")])
        self.assertEqual(p["unallocated_budget_usd"], 15)
        reasons = {(d["ad_variant_id"], d["scope_id"]): d["reason"] for d in p["not_funded"]}
        self.assertEqual(reasons[("ad_12", "scope_29")], "secondary pending")       # D4
        self.assertEqual(reasons[("ad_13", "scope_110")], "secondary 12.0 <= 10 fails")

    def test_case_26_next_ad_fills_the_scope(self):  # D12
        p = self.plan("case_26")
        self.assertEqual(self.steps(p)[:3], [
            ("ad_120", "scope_70", 25, "ad limit ad-limit_06"),
            ("ad_120", "scope_113", 87, "scope cap scope_113"),
            ("ad_117", "scope_70", 50, "budget")])

    def test_case_12_net_value_per_dollar_order(self):  # D1 step 2
        p = self.plan("case_12")
        self.assertEqual([s[:3] for s in self.steps(p)][:2],
                         [("ad_53", "scope_101", 75), ("ad_53", "scope_46", 50)])

    # ---- scored traps (plan.md §5 custom checks) -------------------------------
    def test_case_50_limit_after_as_of_ignored(self):  # T2, D10
        p = self.plan("case_50")
        self.assertEqual(_pairs(p["allocations"]),
                         [("ad_01", "scope_287", 47), ("ad_05", "scope_288", 68)])
        self.assertEqual(p["unallocated_budget_usd"], 51)

    def test_case_62_zero_limit_blocks(self):  # T5c, N1
        p = self.plan("case_62")
        self.assertEqual(_pairs(p["allocations"]), [("ad_136", "scope_675", 62)])
        self.assertEqual(p["unallocated_budget_usd"], 63)

    def test_case_58_pending_never_funded(self):  # T6, D4
        p = self.plan("case_58")
        self.assertEqual(_pairs(p["allocations"]), [("ad_131", "scope_241", 120)])

    def test_case_38_ineligible_scope_gets_nothing(self):  # T5a, N5
        p = self.plan("case_38")
        self.assertNotIn("scope_330", [a["scope"]["scope_id"] for a in p["allocations"]])
        self.assertEqual(_pairs(p["allocations"]), [("ad_67", "scope_329", 145)])

    def test_case_43_min_outcomes_changes_nothing(self):
        fact = dict(kind="min_outcomes", value=9,
                    quote="Require at least 9 confirmed outcomes before funding an unproven option")
        self.assertEqual(_pairs(self.plan("case_43", [fact])["allocations"]),
                         [("ad_41", "scope_333", 160)])

    def test_min_outcomes_removes_small_ads(self):
        # Tests the B5 filter, not the quote check: since S10 a 1000 with a quote
        # that says 9 is refused by record_question_fact, so the fact goes straight
        # into the accepted facts here.
        t = Tools(self.ds, self.req["case_43"])
        t.facts.append(dict(kind="min_outcomes", value=1000, quote="(filter test)",
                            found_in="question", ad_id=None, scope_id=None, effective_on=None))
        p = t.compute_plan()
        self.assertEqual(p["allocations"], [])
        self.assertEqual(p["unallocated_budget_usd"], 160)

    def test_case_59_incentive_books_one(self):  # D6, T16
        p = self.plan("case_59")
        self.assertEqual(_pairs(p["allocations"]), [("ad_101", "scope_340", 135)])
        self.assertEqual(len(p["booking_steps"]), 1)

    def test_case_470_incentive_all_negative_spends_nothing(self):  # D6
        p = self.plan("case_470")
        self.assertEqual((p["allocations"], p["unallocated_budget_usd"]), ([], 135))

    def test_case_642_bound_funds_ad_191(self):  # N11, D4
        bound = dict(kind="secondary_bound", quote=B642, ad_id="ad_191",
                     value={"failures": 0, "unresolved": 2, "denominator": 100})
        self.assertEqual(_pairs(self.plan("case_642", [bound])["allocations"]),
                         [("ad_191", "scope_1462", 140)])

    def test_case_643_bound_fails_no_money_to_ad_191(self):  # N11, D4
        bound = dict(kind="secondary_bound", quote=B643, ad_id="ad_191",
                     value={"failures": 1, "unresolved": 2, "denominator": 100})
        p = self.plan("case_643", [bound])
        self.assertNotIn("ad_191", [a["ad_variant_id"] for a in p["allocations"]])

    def test_case_326_tie_lower_secondary_wins(self):  # D3
        self.assertEqual(_pairs(self.plan("case_326")["allocations"]),
                         [("ad_61", "scope_1240", 135)])

    def test_case_599_wording_removes_ad_61(self):  # T18
        facts = [dict(kind="required_wording", value=True, quote=WORDING_599, ad_id="ad_58",
                      applies_to="rollout"),
                 dict(kind="required_wording", value=False, quote=WORDING_599, ad_id="ad_61",
                      applies_to="rollout")]
        self.assertEqual(_pairs(self.plan("case_599", facts)["allocations"]),
                         [("ad_58", "scope_1358", 135)])

    def test_test_wording_never_removes_an_ad(self):  # S11 rule: case_50
        q = "surfaces the eligible dresser model check before people request a free kit"
        base = _pairs(self.plan("case_50", [])["allocations"])
        facts = [dict(kind="required_wording", value=True, quote=q, ad_id="ad_01",
                      applies_to="test"),
                 dict(kind="required_wording", value=False, quote=q, ad_id="ad_05",
                      applies_to="test")]
        plan = self.plan("case_50", facts)
        self.assertEqual(_pairs(plan["allocations"]), base)
        self.assertEqual(plan["unallocated_budget_usd"], 51)

    def test_rollout_wording_removes_only_the_named_ad_and_scope(self):  # S11 rule
        facts = [dict(kind="required_wording", value=False, quote=WORDING_599, ad_id="ad_61",
                      applies_to="rollout", scope_id="scope_9999")]  # another scope: no effect
        self.assertEqual(_pairs(self.plan("case_599", facts)["allocations"]),
                         _pairs(self.plan("case_599", [])["allocations"]))
        # A true fact alone no longer removes the other ads.
        only_true = [dict(kind="required_wording", value=True, quote=WORDING_599, ad_id="ad_58",
                          applies_to="rollout")]
        self.assertEqual(_pairs(self.plan("case_599", only_true)["allocations"]),
                         _pairs(self.plan("case_599", [])["allocations"]))

    def test_case_36_unit_value_picks_ad_09(self):  # T1
        facts = [dict(kind="unit_value", value=22, quote="$22 per qualifying unit for ad_09",
                      ad_id="ad_09", effective_on="2026-12-15"),
                 dict(kind="unit_value", value=25, quote="$25 for ad_11", ad_id="ad_11",
                      effective_on="2026-12-15")]
        self.assertEqual(_pairs(self.plan("case_36", facts)["allocations"]),
                         [("ad_09", "scope_1379", 125)])

    def test_case_37_and_526_same_text_flipped_data(self):  # T8, T5b
        a37 = _pairs(self.plan("case_37")["allocations"])
        a526 = _pairs(self.plan("case_526")["allocations"])
        self.assertIn(("ad_98", "scope_656", 35), a37)   # Texas cap $35
        self.assertIn(("ad_98", "scope_655", 65), a37)
        self.assertIn(("ad_97", "scope_990", 65), a526)

    def test_sum_rule_and_eligibility_on_all_scored(self):  # T19, T5a
        for r in self.req.values():
            if r["split"] != "scored":
                continue
            p = Tools(self.ds, r).compute_plan()
            eligible = {s["scope_id"] for s in self.ds.scopes(r["case_id"]) if s["eligible"]}
            total = sum(a["allocation_usd"] for a in p["allocations"])
            self.assertAlmostEqual(total + p["unallocated_budget_usd"], r["budget_usd"], places=2,
                                   msg=r["case_id"])
            for a in p["allocations"]:
                self.assertIn(a["scope"]["scope_id"], eligible, r["case_id"])
                self.assertGreater(a["allocation_usd"], 0)


if __name__ == "__main__":
    unittest.main()
