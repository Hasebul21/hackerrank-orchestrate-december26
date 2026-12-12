"""B3 done checks (plan.md §4 B3), DECISIONS.md D1, D2, D9, D10."""
import json
import os
import re
import shutil
import tempfile
import unittest

from tests.helpers import DATASET
from data import Dataset
from tools import TOOL_SCHEMAS, Tools


class ToolsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def tools(self, case_id, **kw):
        return Tools(self.ds, self.req[case_id], **kw)

    def deliveries(self, case_id):
        return {d["delivery_id"]: d for d in self.tools(case_id).get_performance()["deliveries"]}

    def test_case_12_rows_match_d1(self):
        d = self.deliveries("case_12")
        want = {  # delivery: (outcome report, count, secondary report, status)
            "delivery_185": ("outcome-report_370", 19, "secondary-report_206", "final"),
            "delivery_186": ("outcome-report_372", 16, "secondary-report_207", "final"),
            "delivery_188": ("outcome-report_376", 8, "secondary-report_210", "final"),
            "delivery_194": ("outcome-report_388", 15, "secondary-report_216", "final"),
            "delivery_195": ("outcome-report_390", 13, "secondary-report_217", "pending"),
            "delivery_196": ("outcome-report_392", 8, "secondary-report_219", "final"),
            "delivery_187": ("outcome-report_374", 12, "secondary-report_208", "pending"),
            "delivery_193": ("outcome-report_386", 18, "secondary-report_215", "final"),
        }
        for did, (orep, n, srep, status) in want.items():
            self.assertTrue(d[did]["scope_eligible"], did)
            self.assertEqual((d[did]["primary"]["report_id"], d[did]["primary"]["count"]), (orep, n))
            self.assertEqual((d[did]["secondary"]["report_id"], d[did]["secondary"]["status"]),
                             (srep, status))
        self.assertIsNone(d["delivery_195"]["secondary"]["rate_pct"])
        text = json.dumps(self.tools("case_12").get_performance())
        for hidden in ("secondary-report_209", "secondary-report_218"):  # reported 12-17 > as_of
            self.assertNotIn(hidden, text)

    def test_case_01_ids_and_future_report_hidden(self):  # T2
        t = self.tools("case_01")
        d = self.deliveries("case_01")
        self.assertEqual(d["delivery_04"]["secondary"]["report_id"], "secondary-report_04")
        self.assertEqual(d["delivery_04"]["secondary"]["status"], "pending")
        self.assertEqual(d["delivery_04"]["primary"]["report_id"], "outcome-report_08")
        self.assertEqual(d["delivery_03"]["primary"]["report_id"], "outcome-report_06")
        self.assertEqual([l["limit_id"] for l in t.get_limits()["limits"]], ["ad-limit_01"])
        self.assertEqual([c["comparison_id"] for c in t.get_ab_tests()["comparisons"]],
                         ["ab-test_01"])
        self.assertNotIn("secondary-report_05", json.dumps(t.get_performance()))

    def test_case_13_pending_northeast(self):
        d = self.deliveries("case_13")
        self.assertEqual(d["delivery_203"]["secondary"]["status"], "pending")
        self.assertEqual(self.tools("case_13").get_limits()["limits"], [])

    def test_case_50_limit_in_force(self):  # D10
        limits = self.tools("case_50").get_limits()["limits"]
        self.assertEqual([(l["limit_id"], l["max_spend_usd"]) for l in limits],
                         [("ad-limit_10", 47.0)])
        self.assertEqual(limits[0]["replaces"], ["ad-limit_09"])
        self.assertIn("$22 for each arm", limits[0]["reason"])  # N9: reason returned whole

    def test_case_62_blocking_and_not_yet_effective(self):  # T5c, D10
        limits = self.tools("case_62").get_limits()["limits"]
        self.assertEqual([(l["limit_id"], l["blocks"]) for l in limits],
                         [("ad-limit_138", True), ("ad-limit_140", False)])

    def test_case_43_snapshot_on_as_of_wins(self):  # D9, T3
        p = self.deliveries("case_43")["delivery_820"]["primary"]
        self.assertEqual((p["report_id"], p["count"], p["status"]), ("outcome-report_1643", 20, "final"))
        self.assertEqual(p["earlier_snapshots"], ["outcome-report_1642"])

    def test_case_58_funnel_and_pending(self):  # N3, T6
        d = self.deliveries("case_58")["delivery_698"]
        funnel = {f["step"]: f for f in d["funnel"]}
        self.assertEqual(funnel["sandbox_campaign_draft_created"]["count"], 355)
        self.assertEqual(funnel["sandbox_completion_dashboard_rows"]["count"], 25)
        self.assertEqual(funnel["sandbox_completion_dashboard_rows"]["stage"], "funnel")
        self.assertEqual([f["step"] for f in d["funnel"][:3]], ["impressions", "clicks", "interactions"])
        self.assertEqual((d["primary"]["report_id"], d["primary"]["status"], d["primary"]["count"]),
                         ("outcome-report_5213", "pending", None))

    def test_case_37_deck_row_is_funnel(self):  # N3
        rows = [f for d in self.deliveries("case_37").values() for f in d["funnel"]
                if f.get("report_id") == "outcome-report_2773"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["stage"], "funnel")

    def test_peer_and_reference_labels(self):  # T11
        d = self.deliveries("case_68")["delivery_1977"]
        self.assertEqual((d["role"], d["ad_source"], d["named_in_question"], d["scope_eligible"]),
                         ("peer", "peer", True, False))
        self.assertIsNone(d["primary"])  # its outcome event is not this request's success event
        self.assertIn("delivery_736", self.deliveries("case_33"))
        d = self.deliveries("case_46")["delivery_1963"]
        self.assertEqual((d["role"], d["scope_eligible"]), ("client", False))

    def test_case_76_secondary_decoy_ignored(self):  # N4
        ignored = [x["report_id"] for d in self.deliveries("case_76").values()
                   for x in d["secondary_ignored"]]
        self.assertIn("secondary-report_919", ignored)

    def test_scopes_eligibility(self):  # T5a, N12
        scopes = {s["scope_id"]: s for s in self.tools("case_58").get_scopes()["scopes"]}
        self.assertTrue(scopes["scope_241"]["fundable"])
        self.assertFalse(scopes["scope_243"]["fundable"])  # same region, Texas reserve

    def test_creative_missing_elements(self):  # T7
        c = self.tools("case_326").get_creative("ad_58")
        self.assertEqual(c["media"], [])
        self.assertEqual(c["missing"], ["media"])
        self.assertIn("calendar", c["copy"])
        self.assertIn("error", self.tools("case_326").get_creative("ad_999"))

    def test_ad_13_frames_at_segment_starts(self):  # D2
        tmp = tempfile.mkdtemp()
        try:
            c = self.tools("case_34", frames_dir=tmp).get_creative("ad_13", images=True)
            self.assertEqual([(i["time_s"], i["segment_ids"]) for i in c["images"]],
                             [(0.0, ["video-segment_443"]), (3.0, ["video-segment_444"]),
                              (4.0, ["video-segment_473"]), (7.8, ["video-segment_474"])])
            for i in c["images"]:
                self.assertGreater(os.path.getsize(i["file"]), 1000)
        finally:
            shutil.rmtree(tmp)

    def test_question_fact_needs_verbatim_quote(self):  # plan.md §3
        t = self.tools("case_43")
        ok = t.record_question_fact("min_outcomes", 9, "Require at least 9 confirmed outcomes")
        self.assertTrue(ok["accepted"])
        bad = t.record_question_fact("min_outcomes", 5, "Require at least 5 confirmed outcomes")
        self.assertFalse(bad["accepted"])
        lim = self.tools("case_50").record_question_fact("test_price", {"per_arm_usd": 22},
                                                         "$22 for each arm")  # B6 shape
        self.assertEqual(lim["fact"]["found_in"], "ad-limit_10")
        self.assertEqual(len(t.compute_plan()["question_facts"]), 1)

    def test_dispatch_and_schemas(self):
        t = self.tools("case_01")
        names = [s["function"]["name"] for s in TOOL_SCHEMAS]
        for name in names:
            self.assertNotIn("error", t.call(name, {"ad_id": "ad_12"} if name == "get_creative" else
                                         {"kind": "other", "value": 1, "quote": "Seattle"}
                                         if name == "record_question_fact" else {}), name)
        self.assertIn("error", t.call("nope"))
        self.assertIn("error", t.call("get_limits", {"case_id": "case_50"}))  # no cross-case args

    def test_command_line(self):
        import subprocess
        import sys
        tools_py = os.path.join(os.path.dirname(DATASET), "code", "tools.py")
        run = subprocess.run([sys.executable, tools_py, "case_50", "get_limits"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual([l["limit_id"] for l in json.loads(run.stdout)["limits"]], ["ad-limit_10"])
        bad = subprocess.run([sys.executable, tools_py, "case_50", "get_creative", "--ad", "ad_999"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(bad.returncode, 1)

    def test_no_record_after_as_of_in_any_case(self):  # T2 sweep, all 537 requests
        dates = {}
        for db, sql in (("outcome_reports", "SELECT report_id, reported_on FROM outcome_reports"),
                        ("secondary_reports", "SELECT report_id, reported_on FROM secondary_reports"),
                        ("ad_limits", "SELECT limit_id, MAX(reported_on, effective_on) FROM ad_limits"),
                        ("delivery_report", "SELECT delivery_id, delivery_date FROM delivery_report")):
            dates.update(dict(self.ds._conns[db].execute(sql).fetchall()))
        pat = re.compile(r'"((?:delivery|outcome-report|secondary-report|ad-limit)_\d+)"')
        for r in self.ds.requests():
            t = Tools(self.ds, r)
            text = json.dumps([t.get_performance(), t.get_limits()])
            late = [i for i in set(pat.findall(text)) if dates[i] > r["as_of"]]
            self.assertEqual(late, [], r["case_id"])


if __name__ == "__main__":
    unittest.main()
