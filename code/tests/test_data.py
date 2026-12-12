import sqlite3
import unittest

from tests.helpers import DATASET
from data import (Dataset, DatasetNotFound, latest_report, split_media_path, visible)


class VisibleTest(unittest.TestCase):
    rows = [{"id": "before", "reported_on": "2026-01-26"},
            {"id": "on", "reported_on": "2026-01-27"},
            {"id": "after", "reported_on": "2026-01-28"}]

    def test_cutoff_is_inclusive(self):  # T3
        got = [r["id"] for r in visible(self.rows, "2026-01-27")]
        self.assertEqual(got, ["before", "on"])

    def test_every_date_field_must_pass(self):  # N1
        rows = [{"id": "x", "reported_on": "2026-10-07", "effective_on": "2026-10-11"}]
        self.assertEqual(visible(rows, "2026-10-07", ("reported_on", "effective_on")), [])
        self.assertEqual(len(visible(rows, "2026-10-07")), 1)

    def test_bad_dates_raise(self):
        with self.assertRaises(ValueError):
            visible(self.rows, "2026/01/27")
        with self.assertRaises(ValueError):
            visible([{"reported_on": "27-01-2026"}], "2026-01-27")

    def test_latest_report_per_key(self):  # N2
        rows = [{"d": "a", "reported_on": "2026-01-01", "n": 1},
                {"d": "a", "reported_on": "2026-01-05", "n": 2},
                {"d": "b", "reported_on": "2026-01-03", "n": 3}]
        got = latest_report(rows, ("d",))
        self.assertEqual(got[("a",)]["n"], 2)
        self.assertEqual(got[("b",)]["n"], 3)

    def test_split_media_path(self):  # N13
        self.assertEqual(split_media_path(""), [])
        self.assertEqual(split_media_path(None), [])
        self.assertEqual(split_media_path("a.mp4\nb.jpg\n"), ["a.mp4", "b.jpg"])


class DatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = Dataset(DATASET)
        cls.req = {r["case_id"]: r for r in cls.ds.requests()}

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def test_missing_dataset(self):
        with self.assertRaises(DatasetNotFound) as ctx:
            Dataset("/tmp/x-does-not-exist")
        self.assertIn("dataset not found", str(ctx.exception))

    def test_read_only(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.ds._conns["ad_limits"].execute("DELETE FROM ad_limits")

    def test_requests_cover_scored_and_samples(self):
        splits = [r["split"] for r in self.ds.requests()]
        self.assertEqual(splits.count("scored"), 500)
        self.assertEqual(splits.count("sample"), 37)
        self.assertEqual(self.req["case_01"]["budget_usd"], 180)

    def test_case_50_counts_two_ad_limits(self):  # T2, the S04 decision
        as_of = self.req["case_50"]["as_of"]
        limits = self.ds.ad_limits("case_50", as_of)
        self.assertEqual(len(limits), 2)
        self.assertEqual(sorted(r["limit_id"] for r in limits), ["ad-limit_09", "ad-limit_10"])
        in_force = self.ds.limits_in_force("case_50", as_of)[("scope_287", "ad_01")]
        self.assertEqual((in_force["limit_id"], in_force["max_spend_usd"]), ("ad-limit_10", 47.0))

    def test_case_62_limit_not_yet_effective(self):  # N1
        in_force = self.ds.limits_in_force("case_62", self.req["case_62"]["as_of"])
        self.assertEqual(in_force[("scope_674", "ad_135")]["limit_id"], "ad-limit_138")

    def test_case_43_report_on_as_of_counts(self):  # T3
        ids = [r["report_id"] for r in self.ds.outcome_reports("case_43", self.req["case_43"]["as_of"])]
        self.assertIn("outcome-report_1643", ids)

    def test_case_76_latest_visible_count(self):  # N2
        req = self.req["case_76"]
        rows = [r for r in self.ds.outcome_reports("case_76", req["as_of"])
                if r["delivery_id"] == "delivery_850" and r["event"] == req["success_event"]]
        self.assertNotIn("outcome-report_1713", [r["report_id"] for r in rows])
        latest = latest_report(rows, ("delivery_id",))
        self.assertEqual(latest[("delivery_850",)]["count"], 288)

    def test_case_01_secondary_after_as_of_hidden(self):  # T2, D4 example
        ids = [r["report_id"] for r in self.ds.secondary_reports("case_01", self.req["case_01"]["as_of"])]
        self.assertIn("secondary-report_04", ids)
        self.assertNotIn("secondary-report_05", ids)

    def test_ads_split_media(self):  # N13
        ads = {a["ad_id"]: a for a in self.ds.ads(self.req["case_34"]["campaign_id"])}
        self.assertEqual(ads["ad_13"]["media_files"],
                         ["media/starbucks/scheduled-pickup-1094349916323568.mp4"])


if __name__ == "__main__":
    unittest.main()
