"""D19 (S12): indivisible ad-limit blocks are all or nothing, a one-block question books
the block with the highest projected count, the rationale must match (verifier T5), the
evaluator fails a partial block (hard D4), and the code fallback rationale names the goal,
the secondary limit and what would change the plan. No network."""
import unittest

from tests.helpers import DATASET
from tests import test_review
from data import Dataset
from tools import Tools
import agent
import allocate
import evaluate
import verify

BLOCK_CASES = ["case_54", "case_63", "case_197", "case_247", "case_307", "case_308", "case_440",
               "case_477", "case_520", "case_586"]


def limit(lid, usd, reason):
    return {"limit_id": lid, "scope_id": "s1", "ad_id": "ad_1", "max_spend_usd": usd,
            "remaining_capacity": None, "reason": reason}


class BlockAllocationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def plan(self, case_id):
        return Tools(self.ds, self.req[case_id]).compute_plan()

    def test_case_54_books_ad_41_block_whole(self):
        p = self.plan("case_54")
        self.assertEqual(p["allocations"], [{"ad_variant_id": "ad_41",
                                             "scope": {"scope_id": "scope_336"},
                                             "allocation_usd": 150}])
        self.assertEqual(p["unallocated_budget_usd"], 10)
        got = {b["ad_variant_id"]: (b["projected_count"], b["chosen"]) for b in p["blocks"]}
        self.assertEqual(got, {"ad_41": (11, True), "ad_42": (7, False)})
        self.assertIn("the question allows one complete block",
                      [d["reason"] for d in p["not_funded"] if d["ad_variant_id"] == "ad_42"][0])

    def test_every_one_block_case_books_one_whole_block_with_the_top_projection(self):
        for c in BLOCK_CASES:
            p = self.plan(c)
            chosen = [b for b in p["blocks"] if b["chosen"]]
            self.assertEqual(len(chosen), 1, c)
            self.assertEqual(chosen[0]["projected_count"],
                             max(b["projected_count"] for b in p["blocks"]), c)
            self.assertEqual(len(p["allocations"]), 1, c)
            a = p["allocations"][0]
            self.assertEqual((a["ad_variant_id"], a["allocation_usd"]),
                             (chosen[0]["ad_variant_id"], chosen[0]["block_usd"]), c)

    def test_projected_count_rounds_down(self):
        self.assertEqual(allocate.projected_count(150, 1453.08, 108), 11)  # 11.15
        self.assertEqual(allocate.projected_count(71, 1453.08, 156), 7)    # 7.62
        self.assertIsNone(allocate.projected_count(71, 1453.08, None))

    def test_indivisible_block_is_whole_or_nothing(self):
        cand = lambda lim: [{"ad_variant_id": "ad_1", "scope_id": "s1", "limit": lim}]
        block = limit("ad-limit_x", 150, "Signed indivisible booking ... No partial placement.")
        # fits: exactly the block, not the larger budget
        out = allocate.book(cand(block), {"s1": None}, 200)
        self.assertEqual(out["allocations"][0]["allocation_usd"], 150)
        self.assertEqual(out["unallocated_budget_usd"], 50)
        # budget or scope cap too small: $0, never part of it
        for room, budget in (({"s1": None}, 149), ({"s1": 120}, 200)):
            out = allocate.book(cand(block), room, budget)
            self.assertEqual(out["allocations"], [])
            self.assertIn("does not fit", out["steps"][0]["stopped_by"])
        # an ordinary limit still caps: part of it is fine
        out = allocate.book(cand(limit("ad-limit_y", 150, "Weekly cap.")), {"s1": None}, 100)
        self.assertEqual(out["allocations"][0]["allocation_usd"], 100)

    def test_no_block_elsewhere_changes(self):
        for c in ("case_01", "case_26", "case_50", "case_36"):
            self.assertEqual(self.plan(c)["blocks"], [], c)


class BlockTextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def t5(self, rationale):
        tools = Tools(self.ds, self.req["case_54"])
        draft = {"creative_recommendations": [], "comparisons": [], "evidence_refs": [],
                 "rationale": rationale}
        return [e for e in verify.verify_draft(draft, tools.compute_plan(), tools)
                if e.startswith("T5")]

    def test_t5_rationale_must_name_the_booked_block(self):
        self.assertEqual(len(self.t5("Fund ad_42 at $71 and ad_41 at $89.")), 1)
        self.assertEqual(len(self.t5("Fund one block: ad_41 at $150.")), 0)
        self.assertEqual(len(self.t5("Fund one block: ad_41 at $1500.")), 1)

    def test_fallback_rationale_names_goal_limit_and_change(self):
        for c in ("case_54", "case_109", "case_429", "case_13"):
            req = self.req[c]
            text = agent.code_rationale(Tools(self.ds, req).compute_plan(), req)
            self.assertTrue(text.startswith("Goal: "), c)
            self.assertIn("%s %s%%" % (req["secondary_operator"],
                                       agent._fmt_pct(req["secondary_limit_pct"])), text)
            self.assertTrue(verify._CHANGE.search(text), c)   # the verifier's T2 words
            self.assertTrue(evaluate.CHANGE_WORDS.search(text), c)  # the evaluator's D6 words
        req = self.req["case_109"]  # cost_per_outcome
        self.assertIn("Goal: the lowest cost per first confirmed two channel cross post",
                      agent.code_rationale(Tools(self.ds, req).compute_plan(), req))
        req = self.req["case_54"]
        text = agent.code_rationale(Tools(self.ds, req).compute_plan(), req)
        self.assertIn("Goal: the most confirmed", text)
        self.assertIn("ad_41 in scope_336 $150", text)
        self.assertIn("$10 stays unallocated: the question allows one complete block", text)

    def test_fallback_without_request_keeps_the_old_text(self):
        plan = Tools(self.ds, self.req["case_01"]).compute_plan()
        self.assertTrue(agent.code_rationale(plan).startswith("Booked "))


class BlockReviewTest(unittest.TestCase):
    """The evaluator's own D4: a partial indivisible block is a hard FAIL. Uses the
    helpers of test_review.ReviewTest without re-running its tests."""
    setUpClass = test_review.ReviewTest.__dict__["setUpClass"]
    tearDownClass = test_review.ReviewTest.__dict__["tearDownClass"]
    row = test_review.ReviewTest.row
    review = test_review.ReviewTest.review
    failed = test_review.ReviewTest.failed

    def test_partial_block_fails_d4(self):
        def old_plan(r):  # what s12-d18-full-500 wrote for case_54
            r["allocations_json"] = [
                {"ad_variant_id": "ad_42", "scope": {"scope_id": "scope_336"}, "allocation_usd": 71},
                {"ad_variant_id": "ad_41", "scope": {"scope_id": "scope_336"}, "allocation_usd": 89}]
            r["unallocated_budget_usd"] = 0
        bad = self.review("case_54", self.row("case_54", old_plan))
        self.assertIn("D4", self.failed(bad))
        self.assertIn("part of the indivisible ad-limit_713 $150", bad["reason"])
        good = self.review("case_54", self.row("case_54"))
        self.assertEqual(self.failed(good), [])

    def test_hand_check_case_54(self):
        spec = [s for c, _, s in evaluate.HAND_CHECKS if c == "case_54"][0]
        ok, detail = evaluate.hand_check(self.row("case_54"), spec)
        self.assertTrue(ok, detail)


if __name__ == "__main__":
    unittest.main()
