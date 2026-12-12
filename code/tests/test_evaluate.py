"""evaluate.py: the B2 done-when checks plus the traps the scorer must not fall into."""
import copy
import json
import os
import unittest

from tests.helpers import DATASET
import evaluate

SAMPLE = os.path.join(DATASET, "sample_output.csv")


def _row(case_id="case_x", allocations=(), unallocated=100, metrics=(), comparisons=(),
         evidence=()):
    return {
        "case_id": case_id,
        "allocations_json": json.dumps(list(allocations)),
        "unallocated_budget_usd": str(unallocated),
        "decision_metrics_json": json.dumps(list(metrics)),
        "comparisons_json": json.dumps(list(comparisons)),
        "evidence_refs_json": json.dumps(list(evidence)),
    }


def _alloc(ad, scope, usd):
    return {"ad_variant_id": ad, "scope": {"scope_id": scope}, "allocation_usd": usd}


def _metric(ad, scope, value, status="confirmed", meets=True):
    return {"ad_variant_id": ad, "scope": {"scope_id": scope},
            "primary": {"name": "cost_per_outcome", "value": value, "unit": "USD", "status": status},
            "secondary": {"name": "r", "value": value, "unit": "percent", "status": status,
                          "operator": "<=", "limit": 10, "meets_limit": meets}}


class SelfScoreTest(unittest.TestCase):
    def test_samples_against_themselves_are_100(self):
        scored = evaluate.score_file(SAMPLE, SAMPLE, ("dev", "holdout"))
        for name, results in scored.items():
            for metric, (num, den) in evaluate.summarize(results).items():
                self.assertEqual(num, den, "%s %s" % (name, metric))

    def test_split_covers_samples_exactly(self):
        self.assertEqual(len(evaluate.SPLIT["dev"]), 28)
        self.assertEqual(len(evaluate.SPLIT["holdout"]), 9)
        self.assertFalse(set(evaluate.SPLIT["dev"]) & set(evaluate.SPLIT["holdout"]))
        self.assertEqual(set(evaluate.SPLIT["dev"]) | set(evaluate.SPLIT["holdout"]),
                         set(evaluate.read_csv(SAMPLE)))


class ScoreCaseTest(unittest.TestCase):
    def setUp(self):
        self.exp = _row(allocations=[_alloc("ad_1", "s1", 75), _alloc("ad_2", "s2", 50)],
                        unallocated=0, metrics=[_metric("ad_1", "s1", 4.0)],
                        evidence=[{"source_id": "r1", "detail": "x"}])

    def test_order_and_int_vs_float_do_not_matter(self):
        act = _row(allocations=[_alloc("ad_2", "s2", 50.0), _alloc("ad_1", "s1", 75.0)],
                   unallocated=0.0)
        self.assertTrue(evaluate.score_case(self.exp, act)["decision_exact"])

    def test_one_dollar_off_misses_headline(self):
        act = _row(allocations=[_alloc("ad_1", "s1", 74), _alloc("ad_2", "s2", 50)], unallocated=1)
        r = evaluate.score_case(self.exp, act)
        self.assertFalse(r["decision_exact"])
        self.assertEqual(r["pairs"], (2, 2, 2))  # pairs right, amounts wrong

    def test_missing_row_scores_zero_without_crash(self):
        r = evaluate.score_case(self.exp, None)
        self.assertFalse(r["decision_exact"])
        self.assertEqual(r["error"], "missing row")
        self.assertEqual(r["evidence"], (0, 1))

    def test_bad_json_scores_zero_without_crash(self):
        act = copy.deepcopy(self.exp)
        act["comparisons_json"] = "[{"
        r = evaluate.score_case(self.exp, act)
        self.assertFalse(r["decision_exact"])
        self.assertIn("comparisons_json", r["error"])

    def test_duplicate_pair_is_not_exact(self):
        act = _row(allocations=[_alloc("ad_1", "s1", 40), _alloc("ad_1", "s1", 35),
                                _alloc("ad_2", "s2", 50)], unallocated=0)
        self.assertFalse(evaluate.score_case(self.exp, act)["alloc_exact"])

    def test_null_is_not_zero(self):
        exp = _row(metrics=[_metric("ad_1", "s1", None, status="pending", meets=None)])
        act = _row(metrics=[_metric("ad_1", "s1", 0, status="pending", meets=False)])
        f = evaluate.score_case(exp, act)["metric_fields"]
        self.assertEqual((f["primary_value"], f["secondary_value"], f["meets_limit"]), (0, 0, 0))
        self.assertEqual(f["primary_status"], 1)

    def test_comparison_fits_field_must_match(self):
        prop = {"status": "proposed", "comparison_id": None, "arms": ["a", "b"], "varied": [],
                "held_fixed": [], "fits_budget": False, "fits_deadline": True}
        wrong = dict(prop, fits_budget=True)
        exp = _row(comparisons=[prop])
        self.assertEqual(evaluate.score_case(exp, _row(comparisons=[prop]))["comparisons"][0], 1)
        self.assertEqual(evaluate.score_case(exp, _row(comparisons=[wrong]))["comparisons"][0], 0)


if __name__ == "__main__":
    unittest.main()
