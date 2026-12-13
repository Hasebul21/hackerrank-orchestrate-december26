"""B4 done checks (plan.md §4 B4): DECISIONS.md D1, D4 (confirmed S07), N6-N11, T6, T9, T16."""
import csv
import json
import os
import unittest

from tests.helpers import DATASET
from data import Dataset
from tools import Tools
import metrics

BOUND_642 = "The audit handoff records 0 misroutes among the 98 adjudicated checkouts"
BOUND_643 = "The audit handoff records 1 misroutes among the 98 adjudicated checkouts"


class MetricsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def rows(self, case_id, facts=()):
        t = Tools(self.ds, self.req[case_id])
        for f in facts:
            res = t.record_question_fact(**f)
            self.assertTrue(res["accepted"], res)
        plan = t.compute_plan()
        return {(r["ad_variant_id"], r["scope"]["scope_id"]): r for r in plan["decision_metrics"]}

    # ---- pure helpers ----------------------------------------------------------
    def test_meets_limit_exact_and_inclusive(self):  # N6, T9
        self.assertTrue(metrics.meets_limit(82, 1025, "<=", 8))      # exactly 8%
        self.assertFalse(metrics.meets_limit(83, 1025, "<=", 8))
        self.assertTrue(metrics.meets_limit(2, 100, "<=", 2.0))
        self.assertTrue(metrics.meets_limit(88, 100, ">=", 88))
        self.assertFalse(metrics.meets_limit(5, 6, ">=", 88))        # 83.33%
        self.assertIsNone(metrics.meets_limit(None, 100, "<=", 2))   # pending
        self.assertIsNone(metrics.meets_limit(3, 0, "<=", 2))        # zero denominator

    def test_tolerance(self):
        self.assertEqual(metrics.tolerance(0, 100, "<=", 2, 2), 2)   # case_642
        self.assertEqual(metrics.tolerance(1, 100, "<=", 2, 2), 1)   # case_643
        self.assertEqual(metrics.tolerance(5, 100, "<=", 2, 2), 0)   # already over: never negative
        self.assertEqual(metrics.tolerance(90, 100, ">=", 88, 5), 7)  # 95 possible passes, 88 needed

    # ---- every sample row ------------------------------------------------------
    def test_all_270_sample_rows_match(self):
        path = os.path.join(DATASET, "sample_output.csv")
        with open(path, newline="", encoding="utf-8") as fh:
            samples = list(csv.DictReader(fh))
        n = 0
        for s in samples:
            ours = self.rows(s["case_id"])
            want = json.loads(s["decision_metrics_json"])
            self.assertEqual(set(ours), {(e["ad_variant_id"], e["scope"]["scope_id"]) for e in want},
                             s["case_id"])
            for e in want:
                a = ours[(e["ad_variant_id"], e["scope"]["scope_id"])]
                where = "%s %s" % (s["case_id"], e["ad_variant_id"])
                for part in ("primary", "secondary"):
                    self.assertEqual(a[part]["status"], e[part]["status"], where)
                    if e[part]["value"] is None:
                        self.assertIsNone(a[part]["value"], where)
                    else:
                        self.assertAlmostEqual(a[part]["value"], e[part]["value"], 2, where)
                self.assertIs(a["secondary"]["meets_limit"], e["secondary"]["meets_limit"], where)
                for f in ("spend_usd", "qualifying_outcomes"):
                    if f in e:
                        self.assertEqual(a[f], e[f], where)
                n += 1
        self.assertEqual(n, 270)

    def test_case_12_d1_values(self):  # D1
        r = self.rows("case_12")
        want = {("ad_51", "scope_46"): (436.0, False), ("ad_53", "scope_46"): (343.0, True),
                ("ad_50", "scope_46"): (150.0, True), ("ad_53", "scope_101"): (329.0, True),
                ("ad_52", "scope_101"): (266.0, None), ("ad_50", "scope_101"): (132.0, True),
                ("ad_52", "scope_46"): (232.0, None), ("ad_51", "scope_101"): (392.0, False)}
        self.assertEqual(len(r), 8)
        for k, (value, meets) in want.items():
            self.assertEqual(r[k]["primary"]["value"], value, k)
            self.assertIs(r[k]["secondary"]["meets_limit"], meets, k)

    # ---- scored traps ------------------------------------------------------------
    def test_case_58_pending_primary_is_null_not_counted(self):  # T6, D4, N8
        r = self.rows("case_58")
        ad184 = r[("ad_184", "scope_241")]
        self.assertEqual(ad184["primary"], {"name": "cost_per_outcome", "value": None,
                                            "unit": "USD", "status": "pending"})
        self.assertIsNone(ad184["qualifying_outcomes"])   # null, never 0 or 17
        t = Tools(self.ds, self.req["case_58"]).compute_plan()
        basis = [b for b in t["metric_basis"] if "delivery_698" in b["delivery_ids"]][0]
        self.assertEqual(basis["delivery_ids"], ["delivery_698", "delivery_699"])  # pooled
        self.assertNotIn("outcome-report_5214", basis["refs"])  # final count after as_of
        ad131 = r[("ad_131", "scope_241")]
        self.assertEqual(ad131["primary"]["status"], "confirmed")
        self.assertTrue(ad131["secondary"]["meets_limit"])

    def test_case_59_incentive_formula(self):  # T16, N7
        r = self.rows("case_59")
        self.assertEqual(r[("ad_101", "scope_340")]["primary"]["value"], 46.65)  # floor 21.09 -> 21
        self.assertEqual(r[("ad_102", "scope_340")]["primary"]["value"], 26.0)   # floor 28.998 -> 28
        # D6 (S07): an estimate of future orders, not a settled result
        self.assertEqual(r[("ad_101", "scope_340")]["primary"]["status"], "projected")
        self.assertEqual(r[("ad_102", "scope_340")]["primary"]["status"], "projected")

    def test_case_76_ge_limit(self):  # T9, N2
        r = self.rows("case_76")
        self.assertFalse(r[("ad_21", "scope_353")]["secondary"]["meets_limit"])  # 83.33%
        self.assertTrue(r[("ad_23", "scope_353")]["secondary"]["meets_limit"])   # 88.18%
        self.assertEqual(r[("ad_21", "scope_353")]["qualifying_outcomes"], 288)   # not 128

    def test_case_38_exactly_at_limit_passes(self):  # N6
        s = self.rows("case_38")[("ad_67", "scope_329")]["secondary"]
        self.assertEqual((s["value"], s["meets_limit"]), (8.0, True))
        basis = Tools(self.ds, self.req["case_38"]).compute_plan()["metric_basis"]
        b = [x for x in basis if "secondary-report_" in " ".join(x["refs"])
             and x["secondary"].get("numerator") == 82][0]
        self.assertEqual(b["secondary"]["denominator"], 1025)

    def test_counts_only_when_question_asks(self):  # S07 decision, plan.md B4
        s = self.rows("case_38")[("ad_67", "scope_329")]["secondary"]
        self.assertNotIn("numerator", s)
        self.assertNotIn("denominator", s)
        fact = dict(kind="report_counts", value=True,
                    quote="caps the stock-related cancellation rate at 8%")
        s = self.rows("case_38", [fact])[("ad_67", "scope_329")]["secondary"]
        self.assertEqual((s["numerator"], s["denominator"]), (82, 1025))

    def test_zero_outcomes_is_unavailable_not_zero(self):
        a = self.rows("case_55")[("ad_46", "scope_338")]
        self.assertEqual(a["qualifying_outcomes"], 0)  # measured zero
        self.assertEqual((a["primary"]["value"], a["primary"]["status"]), (None, "unavailable"))

    def test_case_642_worst_case_meets(self):  # N11, D4
        bound = dict(kind="secondary_bound", quote=BOUND_642, ad_id="ad_191",
                     value={"failures": 0, "unresolved": 2, "denominator": 100})
        s = self.rows("case_642", [bound])[("ad_191", "scope_1462")]["secondary"]
        self.assertEqual((s["best_case"], s["worst_case"], s["max_additional_failures"]), (0.0, 2.0, 2))
        self.assertEqual((s["value"], s["status"], s["meets_limit"]), (2.0, "projected", True))

    def test_case_643_worst_case_fails(self):  # N11, D4
        bound = dict(kind="secondary_bound", quote=BOUND_643, ad_id="ad_191",
                     value={"failures": 1, "unresolved": 2, "denominator": 100})
        s = self.rows("case_643", [bound])[("ad_191", "scope_1464")]["secondary"]
        self.assertEqual((s["best_case"], s["worst_case"], s["max_additional_failures"]), (1.0, 3.0, 1))
        self.assertIs(s["meets_limit"], False)

    def test_pending_without_bound_stays_null(self):  # D4
        s = self.rows("case_642")[("ad_191", "scope_1462")]["secondary"]
        self.assertEqual((s["value"], s["status"], s["meets_limit"]), (None, "pending", None))

    def test_bound_with_wrong_denominator_is_rejected(self):
        # S11: the tool now rejects it (neither 50 nor 48 is written in the quote), so the
        # secondary stays pending.
        t = Tools(self.ds, self.req["case_642"])
        res = t.record_question_fact("secondary_bound", {"failures": 0, "unresolved": 2,
                                     "denominator": 50}, BOUND_642, ad_id="ad_191")
        self.assertFalse(res["accepted"])
        s = self.rows("case_642")[("ad_191", "scope_1462")]["secondary"]
        self.assertEqual(s["status"], "pending")

    def test_bad_bound_value_not_accepted(self):
        t = Tools(self.ds, self.req["case_642"])
        res = t.record_question_fact("secondary_bound", 2, BOUND_642, ad_id="ad_191")
        self.assertFalse(res["accepted"])

    def test_no_value_for_net_value_is_unavailable(self):  # T1: case_36 needs a question fact
        r = self.rows("case_36")
        self.assertTrue(r)
        self.assertTrue(all(x["primary"]["status"] == "unavailable" for x in r.values()))


if __name__ == "__main__":
    unittest.main()
