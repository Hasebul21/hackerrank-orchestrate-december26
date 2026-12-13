"""D18 (S12): ad records and every decision-row delivery as code evidence refs, the
50 ms C3 tolerance, and media paths swapped for their ad's ID before the verifier."""
import json
import shutil
import tempfile
import unittest

from tests.helpers import DATASET
from tests.test_agent import GOOD_01, call, scripted
from data import Dataset
from tools import Tools
import agent
import evidence
import verify

SHARED = "media/chagee/tiramisu-teas-1-1714832280077078-01.jpg"  # ad_102/103/104/175/176
OWN_106 = "media/chagee/tiramisu-teas-2-1891550318706123-01.jpg"  # ad_106 only
DUNKIN = "media/dunkin/app-linked-breakfast-bundle-preview-3066598337020872.jpg"  # ad_17


def rules(errors):
    return sorted(set(e.split()[0] for e in errors))


def creative(ad_id, reference, source_id=None):
    return {"ad_variant_id": ad_id, "element": "video opening", "reference": reference,
            "proposed_change": "Open on the product.", "reason": "Test it first.",
            "source_id": source_id}


class D18Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def tools(self, case_id):
        return Tools(self.ds, self.req[case_id])

    # ---- Scorer B: every decision row's delivery, with spend and why not funded ----
    def test_every_decision_row_delivery_is_cited(self):
        tools = self.tools("case_22")
        plan = tools.compute_plan()
        refs = {r["source_id"]: r["detail"] for r in plan["evidence_refs"]}
        for basis in plan["metric_basis"]:
            for did in basis["delivery_ids"]:
                self.assertIn(did, refs)
        # ad_98 in scope_23 passes but the scope cap was used by ad_99 (sample cites it)
        self.assertIn("$54 spent", refs["delivery_364"])
        self.assertIn("not funded: no room: scope cap scope_23", refs["delivery_364"])
        # ad_97 in scope_109: its secondary is pending
        self.assertIn("not funded: secondary pending", refs["delivery_355"])
        funded = {(a["ad_variant_id"], a["scope"]["scope_id"]) for a in plan["allocations"]}
        perf = {d["delivery_id"]: d for d in tools.get_performance()["deliveries"]}
        for did, detail in refs.items():
            if did in perf and (perf[did]["ad_id"], perf[did]["scope_id"]) in funded:
                self.assertNotIn("not funded", detail)

    def test_failed_rule_is_the_reason_given(self):
        refs = {r["source_id"]: r["detail"]
                for r in self.tools("case_13").compute_plan()["evidence_refs"]}
        self.assertIn("not funded: secondary pending", refs["delivery_209"])  # ad_54 West Coast

    # ---- Scorer A: ad records only for ads whose own text the plan used ----------
    def test_no_ad_record_without_a_wording_fact_or_creative(self):
        refs = self.tools("case_17").compute_plan()["evidence_refs"]
        self.assertEqual([r for r in refs if r["source_id"].startswith("ad_")], [])

    def test_wording_fact_adds_that_ad_only(self):
        tools = self.tools("case_17")
        tools.facts.append({"kind": "required_wording", "value": False, "applies_to": "test",
                            "quote": "Use the wording on the live ads", "found_in": "question",
                            "ad_id": "ad_74", "scope_id": None, "effective_on": None})
        refs = {r["source_id"]: r["detail"] for r in tools.compute_plan()["evidence_refs"]}
        self.assertEqual(sorted(k for k in refs if k.startswith("ad_")), ["ad_74"])
        self.assertIn("Panchvati, Nashik", refs["ad_74"])  # the ad's own copy

    def test_creative_adds_its_ad_record_after_the_models_refs(self):
        tools = self.tools("case_636")
        plan = tools.compute_plan()
        draft = {"creative_recommendations": [creative("ad_139", "")],
                 "comparisons": [], "evidence_refs": [{"source_id": "delivery_810",
                                                       "detail": "model words"}],
                 "rationale": "x"}
        refs = agent.build_row(self.req["case_636"], plan, draft, ads=tools._ads)[
            "evidence_refs_json"]
        ids = [r["source_id"] for r in refs]
        self.assertEqual(ids[0], "delivery_810")
        self.assertEqual(refs[0]["detail"], "model words")
        self.assertIn("ad_139", ids)
        self.assertNotIn("ad_142", ids)  # the other decision ad: no creative, no fact
        self.assertIn("check the result in your practice organization",
                      [r for r in refs if r["source_id"] == "ad_139"][0]["detail"])
        # without ads (old callers) nothing is added
        self.assertNotIn("ad_139", [r["source_id"] for r in agent.build_row(
            self.req["case_636"], plan, draft)["evidence_refs_json"]])

    # ---- C3: a bound written to 0.1 s matches within 50 ms ------------------------
    def c3(self, case_id, ad_id, reference):
        tools = self.tools(case_id)
        draft = {"creative_recommendations": [creative(ad_id, reference)], "comparisons": [],
                 "evidence_refs": [], "rationale": "x"}
        return [e for e in verify.verify_draft(draft, tools.compute_plan(), tools)
                if e.startswith("C3")]

    def test_c3_accepts_a_bound_rounded_to_a_tenth(self):
        self.assertEqual(self.c3("case_192", "ad_201", "00:33.0–00:34.6"), [])  # 33011-34610 ms
        self.assertEqual(self.c3("case_192", "ad_201", "00:33.011–00:34.61"), [])

    def test_c3_still_rejects_a_time_off_by_100_ms(self):
        self.assertEqual(len(self.c3("case_246", "ad_207", "00:00–00:02.9")), 1)  # end 3000 ms
        self.assertEqual(len(self.c3("case_246", "ad_207", "00:00–00:03")), 0)

    # ---- R1b: media path -> ad ID only when the owner is clear -------------------
    def test_path_in_a_creative_becomes_its_own_ad(self):
        ads = self.tools("case_446")._ads
        draft = {"creative_recommendations": [creative("ad_102", "", SHARED)],
                 "evidence_refs": [{"source_id": SHARED, "detail": "image"}]}
        out, swaps = agent.resolve_media_paths(draft, ads)
        self.assertEqual(out["creative_recommendations"][0]["source_id"], "ad_102")
        # shared by 5 ads, but only ad_102 is named by a recommendation
        self.assertEqual(out["evidence_refs"][0]["source_id"], "ad_102")
        self.assertEqual(len(swaps), 2)
        self.assertEqual(draft["evidence_refs"][0]["source_id"], SHARED)  # input untouched

    def test_single_owner_path_is_swapped_shared_path_is_left(self):
        tools = self.tools("case_446")
        draft = {"creative_recommendations": [], "comparisons": [], "rationale": "x",
                 "evidence_refs": [{"source_id": OWN_106, "detail": "a"},
                                   {"source_id": SHARED, "detail": "b"}]}
        out, swaps = agent.resolve_media_paths(draft, tools._ads)
        self.assertEqual([r["source_id"] for r in out["evidence_refs"]], ["ad_106", SHARED])
        errors = verify.verify_draft(out, tools.compute_plan(), tools)
        self.assertTrue(any(e.startswith("R1") and SHARED in e for e in errors))
        self.assertFalse(any(OWN_106 in e for e in errors))

    def test_path_of_another_ad_in_a_creative_is_left(self):
        ads = self.tools("case_446")._ads
        draft = {"creative_recommendations": [creative("ad_101", "", OWN_106)]}
        out, swaps = agent.resolve_media_paths(draft, ads)
        self.assertEqual(out["creative_recommendations"][0]["source_id"], OWN_106)
        self.assertEqual(swaps, [])

    def test_malformed_draft_is_passed_through(self):
        ads = self.tools("case_446")._ads
        for bad in ({"creative_recommendations": "x", "evidence_refs": "y"},
                    {"evidence_refs": [None, "z", {"source_id": 3}]}):
            self.assertEqual(agent.resolve_media_paths(bad, ads), (bad, []))

    def test_run_case_swaps_before_the_check_and_traces_the_models_args(self):
        draft = json.loads(json.dumps(GOOD_01))
        draft["evidence_refs"].append({"source_id": DUNKIN, "detail": "peer image"})
        chat = scripted([[call("compute_plan", {})], [call("submit_draft", draft)]])
        tmp = tempfile.mkdtemp()
        try:
            out = agent.run_case(self.ds, self.req["case_01"], chat_fn=chat, trace_dir=tmp)
        finally:
            shutil.rmtree(tmp)
        trace = out["trace"]
        self.assertFalse(trace["fallback"])
        self.assertEqual(trace["verifier"][0]["errors"], [])
        self.assertEqual(trace["verifier"][0]["media_swaps"],
                         ["evidence_refs[1]: %s -> ad_17" % DUNKIN])
        sent = [c for c in trace["tool_calls"] if c["name"] == "submit_draft"][0]["arguments"]
        self.assertEqual(sent["evidence_refs"][1]["source_id"], DUNKIN)
        ids = [r["source_id"] for r in out["row"]["evidence_refs_json"]]
        self.assertIn("ad_17", ids)
        self.assertIn("ad_13", ids)  # the creative's ad record (Scorer A)
        self.assertNotIn(DUNKIN, ids)


if __name__ == "__main__":
    unittest.main()
