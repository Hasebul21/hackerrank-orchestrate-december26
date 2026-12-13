"""agent.run_case with a scripted fake model (no network): option A merge, one
retry, code fallback, traces without secrets, images as file paths."""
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

FAKE_KEY = "sk-test-not-a-real-key-123"


def call(name, args, n=[0]):
    n[0] += 1
    return {"id": "call_%d" % n[0], "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


def scripted(turns, seen=None):
    """A fake llm.chat: each turn is a list of tool calls (or a text reply)."""
    turns = list(turns)

    def chat(messages, purpose, case_id=None, max_tokens=0, extra=None):
        if seen is not None:
            seen.append([dict(m) for m in messages])
        step = turns.pop(0)
        msg = ({"role": "assistant", "content": step} if isinstance(step, str)
               else {"role": "assistant", "content": None, "tool_calls": step})
        return {"response": {"choices": [{"message": msg}]},
                "ledger": {"prompt_tokens": 1000, "completion_tokens": 100, "cost_usd": 0.003,
                           "model": "test/model", "latency_ms": 5, "generation_id": "gen"}}
    return chat


GOOD_01 = {
    "creative_recommendations": [{
        "ad_variant_id": "ad_13", "element": "video opening", "reference": "00:03–00:04",
        "proposed_change": "Open with the phone shot.", "source_id": "video-segment_02",
        "reason": "Test it up front and measure completed orders."}],
    "comparisons": [
        {"status": "analyzed", "comparison_id": "ab-test_01", "arms": ["X", "Y"],
         "varied": ["video attached versus text only"],
         "held_fixed": ["copy", "CTA", "offer", "audience", "placement", "spend"],
         "finding": "Video was cheaper at $6 per order but 12% uninstalls missed the 10% limit; "
                    "text passed at 4% and $9."},
        {"status": "proposed", "comparison_id": None,
         "arms": ["current opening", "order ahead shown first"], "varied": ["opening scene"],
         "held_fixed": ["Seattle audience", "copy"], "estimated_cost_usd": 999,
         "decision_rule": "Switch if the edit lowers cost per order and uninstalls stay at or "
                          "below 10% after both arms settle."}],
    "evidence_refs": [{"source_id": "secondary-report_04",
                       "detail": "Seattle text uninstalls pending until Jun 8"}],
    "rationale": "Use Boston text and the Seattle video. The Seattle text report arrives Jun 8; "
                 "a passing result there would change the plan.",
}


class AgentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": FAKE_KEY,
                                                "OPENROUTER_MODEL": "test/model"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp)

    def run_case(self, case_id, turns, seen=None):
        return agent.run_case(self.ds, self.req[case_id], chat_fn=scripted(turns, seen),
                              trace_dir=self.tmp)

    def test_accepted_draft_keeps_code_numbers(self):
        out = self.run_case("case_01", [
            [call("get_scopes", {}), call("record_question_fact", {
                "kind": "test_requested", "value": True,
                "quote": "propose a single opening-shot test with a timestamp"})],
            [call("submit_draft", GOOD_01)]])
        row, trace = out["row"], out["trace"]
        self.assertFalse(trace["fallback"])
        self.assertEqual(trace["verifier"], [{"attempt": 1, "errors": []}])
        plan = Tools(self.ds, self.req["case_01"]).compute_plan()
        # Option A: every computed column is the code's.
        self.assertEqual(row["allocations_json"], plan["allocations"])
        self.assertEqual(row["unallocated_budget_usd"], 15)
        self.assertEqual(row["decision_metrics_json"], plan["decision_metrics"])
        analyzed, proposed = row["comparisons_json"]
        self.assertEqual(analyzed["arms"], ["arm_01", "arm_02"])  # recorded arm IDs, not "X", "Y"
        self.assertTrue(analyzed["finding"].startswith("Video was cheaper"))
        self.assertNotIn("estimated_cost_usd", proposed)  # the model cannot add a number
        self.assertEqual(proposed["arms"], ["current opening", "order ahead shown first"])
        self.assertEqual(row["creative_recommendations_json"][0]["source_id"], "video-segment_02")
        self.assertEqual(trace["question_facts"][0]["kind"], "test_requested")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "case_01.json")))

    def test_code_evidence_refs_added_after_the_models(self):
        out = self.run_case("case_01", [[call("submit_draft", GOOD_01)]])
        refs = out["row"]["evidence_refs_json"]
        ids = [r["source_id"] for r in refs]
        self.assertEqual(refs[0]["detail"], "Seattle text uninstalls pending until Jun 8")  # model's
        self.assertEqual(len(ids), len(set(ids)))
        for rid in ("case_01", "scope_29", "scope_110", "outcome-report_06", "secondary-report_03",
                    "ad-limit_01", "delivery_03", "ab-test_01"):
            self.assertIn(rid, ids)
        # D18: ad_13 in Boston is not funded; its delivery is cited, with why
        detail = [r["detail"] for r in refs if r["source_id"] == "delivery_01"][0]
        self.assertIn("not funded: secondary", detail)

    def test_code_refs_pass_the_verifier_and_stay_out_of_the_tool_result(self):
        seen = []
        tools = Tools(self.ds, self.req["case_01"])
        plan = tools.compute_plan()
        draft = dict(GOOD_01, evidence_refs=plan["evidence_refs"])
        self.assertEqual(agent.verify.verify_draft(draft, plan, tools), [])
        self.run_case("case_01", [[call("compute_plan", {})], [call("submit_draft", GOOD_01)]],
                      seen)
        tool_msg = [m for m in seen[1] if m["role"] == "tool"][0]
        text = tool_msg["content"][0]["text"] if isinstance(tool_msg["content"], list) \
            else tool_msg["content"]
        self.assertNotIn("evidence_refs", json.loads(text))

    def test_cache_breakpoints_on_system_and_last_message_only(self):
        seen = []
        self.run_case("case_01", [[call("get_scopes", {})], [call("submit_draft", GOOD_01)]], seen)
        msgs = seen[1]
        marked = [i for i, m in enumerate(msgs) if isinstance(m.get("content"), list)
                  and any("cache_control" in p for p in m["content"])]
        self.assertEqual(marked, [0, len(msgs) - 1])
        self.assertEqual(msgs[0]["content"][0]["text"], agent.system_prompt())
        # the trace keeps plain strings
        out = self.run_case("case_01", [[call("submit_draft", GOOD_01)]])
        self.assertIsInstance(out["trace"]["messages"][0]["content"], str)

    def test_one_retry_then_accepted(self):
        bad = dict(GOOD_01, rationale="Use Boston text and the Seattle video.")  # T2
        out = self.run_case("case_01", [[call("submit_draft", bad)],
                                        [call("submit_draft", GOOD_01)]])
        v = out["trace"]["verifier"]
        self.assertEqual([x["attempt"] for x in v], [1, 2])
        self.assertTrue(v[0]["errors"][0].startswith("T2"))
        self.assertEqual(v[1]["errors"], [])
        self.assertFalse(out["trace"]["fallback"])

    def test_two_rejections_fall_back_to_code(self):
        bad = dict(GOOD_01, rationale="Seattle costs $7.25 per order; this would change the plan.")
        out = self.run_case("case_01", [[call("submit_draft", bad)],
                                        [call("submit_draft", bad)]])
        self.assertTrue(out["trace"]["fallback"])
        self.assertIn("rejected 2", out["trace"]["fallback_reason"])
        plan = Tools(self.ds, self.req["case_01"]).compute_plan()
        self.assertEqual(out["row"], agent.code_row(self.req["case_01"], plan))

    def test_text_reply_is_nudged_then_falls_back(self):
        out = self.run_case("case_01", ["Here is my plan.", "Still text."])
        self.assertTrue(out["trace"]["fallback"])
        self.assertEqual(out["trace"]["turns"], 2)

    def test_secret_in_trace_stops_the_run(self):
        with self.assertRaises(agent.SecretInTrace):
            self.run_case("case_01", ["my key is " + FAKE_KEY, "sk-or-v1-abc"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "case_01.json")))

    def test_images_sent_as_parts_and_traced_as_paths(self):
        # D2: case_34 ad_13 frames at 0, 3, 4 and 7.8 s go to the model as image input.
        seen = []
        out = self.run_case("case_34", [
            [call("get_creative", {"ad_id": "ad_13", "images": True})],
            "done", "done"], seen)
        last = seen[-1]
        parts = [p for m in last if isinstance(m.get("content"), list) for p in m["content"]]
        self.assertEqual(sum(p.get("type") == "image_url" for p in parts), 4)
        with open(os.path.join(self.tmp, "case_34.json"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn("base64", text)
        self.assertEqual(text.count('"type": "image_file"'), 4)

    def test_merge_comparisons_ignores_unknown_and_numbers(self):
        code_rows = [{"status": "proposed", "comparison_id": None, "arms": ["a", "b"],
                      "varied": ["v"], "held_fixed": ["h"], "decision_rule": "r",
                      "estimated_cost_usd": 50, "fits_budget": False}]
        merged = agent.merge_comparisons(code_rows, [
            {"status": "proposed", "comparison_id": None, "arms": ["x", "y"],
             "fits_budget": True, "estimated_cost_usd": 1}])
        self.assertEqual(merged[0]["arms"], ["x", "y"])
        self.assertEqual((merged[0]["estimated_cost_usd"], merged[0]["fits_budget"]), (50, False))


if __name__ == "__main__":
    unittest.main()
