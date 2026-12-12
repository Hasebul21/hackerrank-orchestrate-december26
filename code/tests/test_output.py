"""main.py, writer.py and validate.py together: the B1 done-when checks."""
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests.helpers import CODE, DATASET, REPO
import validate
import writer

PY = sys.executable  # run with .venv/bin/python, so subprocesses use it too


def run(args, cwd):
    return subprocess.run([PY] + args, cwd=cwd, capture_output=True, text=True)


class MainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_same_output_from_root_and_code(self):
        a, b = os.path.join(self.tmp, "a.csv"), os.path.join(self.tmp, "b.csv")
        r1 = run(["code/main.py", "--cases", "case_01", "--out", a], REPO)
        r2 = run(["main.py", "--cases", "case_01", "--out", b], CODE)
        self.assertEqual((r1.returncode, r2.returncode), (0, 0), r1.stderr + r2.stderr)
        with open(a, "rb") as fa, open(b, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())

    def test_case_01_code_row(self):
        out = os.path.join(self.tmp, "o.csv")
        self.assertEqual(run(["code/main.py", "--cases", "case_01", "--out", out], REPO).returncode, 0)
        with open(out, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["case_id"], "case_01")
        self.assertEqual(row["allocations_json"],  # B5, D12; compact JSON, whole dollars as ints
                         '[{"ad_variant_id":"ad_13","scope":{"scope_id":"scope_29"},"allocation_usd":110},'
                         '{"ad_variant_id":"ad_12","scope":{"scope_id":"scope_110"},"allocation_usd":55}]')
        self.assertEqual(row["unallocated_budget_usd"], "15")
        self.assertIn("ad limits 1", row["rationale"])

    def test_case_50_rationale_counts_two_limits(self):
        out = os.path.join(self.tmp, "o.csv")
        run(["code/main.py", "--cases", "case_50", "--out", out], REPO)
        with open(out, newline="", encoding="utf-8") as fh:
            row = next(csv.DictReader(fh))
        self.assertIn("ad limits 2,", row["rationale"])

    def test_bad_dataset_and_unknown_case(self):
        r = run(["code/main.py", "--dataset", "/tmp/x", "--out", os.path.join(self.tmp, "o.csv")], REPO)
        self.assertEqual(r.returncode, 2)
        self.assertIn("dataset not found: /tmp/x", r.stderr)
        r = run(["code/main.py", "--cases", "case_999", "--out", os.path.join(self.tmp, "o.csv")], REPO)
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown case ID", r.stderr)

    def test_self_check_passes(self):
        r = run(["code/main.py", "--check"], REPO)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("all checks passed", r.stdout)

    def test_full_run_is_valid(self):
        out = os.path.join(self.tmp, "full.csv")
        self.assertEqual(run(["code/main.py", "--out", out], REPO).returncode, 0)
        count, errors = validate.validate(out, os.path.join(DATASET, "marketing_requests.csv"))
        self.assertEqual((count, errors), (500, []))


class WriterTest(unittest.TestCase):
    def test_header_matches_dataset_byte_for_byte(self):
        writer.check_header(DATASET)  # raises on mismatch
        with open(os.path.join(DATASET, "output.csv"), "rb") as fh:
            self.assertEqual(fh.readline().rstrip(b"\n"), ",".join(writer.HEADER).encode())

    def test_lf_compact_and_round_trip(self):
        path = os.path.join(tempfile.mkdtemp(), "w.csv")
        row = {c: [] for c in writer.JSON_COLUMNS}
        row.update({"case_id": "case_x", "unallocated_budget_usd": 5,
                    "rationale": 'Has "quotes", commas\nand a newline.'})
        row["evidence_refs_json"] = [{"source_id": "s_1", "detail": "é"}]
        writer.write_rows(path, [row])
        with open(path, "rb") as fh:
            self.assertNotIn(b"\r", fh.read())
        with open(path, newline="", encoding="utf-8") as fh:
            back = next(csv.DictReader(fh))
        self.assertEqual(back["rationale"], row["rationale"])
        self.assertEqual(back["evidence_refs_json"], '[{"source_id":"s_1","detail":"é"}]')
        shutil.rmtree(os.path.dirname(path))


class ValidatorTest(unittest.TestCase):
    """The validator accepts the 37 worked samples and rejects each broken copy."""
    requests = os.path.join(DATASET, "sample_marketing_requests.csv")
    sample = os.path.join(DATASET, "sample_output.csv")

    def broken(self, mutate):
        with open(self.sample, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        mutate(rows)
        path = os.path.join(tempfile.mkdtemp(), "bad.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=writer.HEADER, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        count, errors = validate.validate(path, self.requests)
        shutil.rmtree(os.path.dirname(path))
        return errors

    def test_samples_are_valid(self):
        self.assertEqual(validate.validate(self.sample, self.requests), (37, []))

    def test_missing_row(self):
        self.assertTrue(self.broken(lambda rows: rows.pop()))

    def test_budget_does_not_balance(self):
        def mutate(rows):
            rows[0]["unallocated_budget_usd"] = "16"
        self.assertTrue(any("!= budget" in e for e in self.broken(mutate)))

    def test_json_not_compact(self):
        def mutate(rows):
            rows[0]["comparisons_json"] = json.dumps(json.loads(rows[0]["comparisons_json"]))
        self.assertTrue(any("not compact" in e for e in self.broken(mutate)))

    def test_bad_status(self):
        def mutate(rows):
            m = json.loads(rows[0]["decision_metrics_json"])
            m[0]["primary"]["status"] = "final"
            rows[0]["decision_metrics_json"] = writer.compact(m)
        self.assertTrue(any("status 'final'" in e for e in self.broken(mutate)))

    def test_proposed_test_needs_null_id(self):
        def mutate(rows):
            for row in rows:
                comps = json.loads(row["comparisons_json"])
                for c in comps:
                    if c.get("status") == "proposed":
                        c["comparison_id"] = "ab-test_99"
                        row["comparisons_json"] = writer.compact(comps)
                        return
        self.assertTrue(any("null comparison_id" in e for e in self.broken(mutate)))


if __name__ == "__main__":
    unittest.main()
