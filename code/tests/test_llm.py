"""llm.py without the network: a fake opener stands in for urlopen."""
import io
import json
import os
import shutil
import tempfile
import unittest
import urllib.error
from unittest import mock

from tests.helpers import CODE  # noqa: F401  (puts code/ on sys.path)
import llm

FAKE_KEY = "sk-test-not-a-real-key"
ENV = {"OPENROUTER_API_KEY": FAKE_KEY, "OPENROUTER_MODEL": "test/model"}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def opener_returning(payload, seen=None):
    def opener(request, timeout):
        if seen is not None:
            seen.append(request)
        return FakeResponse(json.dumps(payload).encode("utf-8"))
    return opener


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ledger = os.path.join(self.tmp, "sub", "ledger.jsonl")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def lines(self):
        with open(self.ledger, encoding="utf-8") as fh:
            return [json.loads(l) for l in fh]

    def test_cost_uses_d5_prices(self):
        self.assertAlmostEqual(llm.cost_usd(1000000, 0), 2.0)
        self.assertAlmostEqual(llm.cost_usd(0, 1000000), 10.0)
        self.assertAlmostEqual(llm.cost_usd(12, 3), 0.000054)

    def test_success_writes_one_ledger_line(self):
        payload = {"id": "gen-1", "model": "test/model",
                   "choices": [{"message": {"content": "pong"}}],
                   "usage": {"prompt_tokens": 12, "completion_tokens": 3, "cost": 0.00005}}
        seen = []
        with mock.patch.dict(os.environ, ENV):
            out = llm.chat([{"role": "user", "content": "hi"}], purpose="ping", case_id="case_50",
                           ledger_path=self.ledger, opener=opener_returning(payload, seen))
        self.assertEqual(out["text"], "pong")
        [line] = self.lines()
        self.assertEqual((line["ok"], line["purpose"], line["case_id"]), (True, "ping", "case_50"))
        self.assertEqual((line["prompt_tokens"], line["completion_tokens"], line["total_tokens"]),
                         (12, 3, 15))
        self.assertAlmostEqual(line["cost_usd"], 0.000054)
        self.assertEqual(line["openrouter_cost_usd"], 0.00005)
        body = json.loads(seen[0].data.decode("utf-8"))
        self.assertEqual(body["model"], "test/model")

    def test_key_never_in_ledger(self):
        payload = {"choices": [{"message": {"content": "x"}}], "usage": {}}
        with mock.patch.dict(os.environ, ENV):
            llm.chat([{"role": "user", "content": "hi"}], purpose="t",
                     ledger_path=self.ledger, opener=opener_returning(payload))
        with open(self.ledger, encoding="utf-8") as fh:
            self.assertNotIn(FAKE_KEY, fh.read())

    def test_failed_call_is_logged_then_raised(self):
        def opener(request, timeout):
            raise urllib.error.HTTPError(llm.ENDPOINT, 401, "Unauthorized", {}, None)
        with mock.patch.dict(os.environ, ENV):
            with self.assertRaises(urllib.error.HTTPError):
                llm.chat([{"role": "user", "content": "hi"}], purpose="t",
                         ledger_path=self.ledger, opener=opener)
        [line] = self.lines()
        self.assertEqual((line["ok"], line["error"], line["cost_usd"]), (False, "HTTP 401", 0.0))

    def test_missing_config_makes_no_call(self):
        def opener(request, timeout):
            raise AssertionError("must not call the network")
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(llm, "load_env", lambda: None):
            with self.assertRaises(llm.LLMConfigError):
                llm.chat([], purpose="t", ledger_path=self.ledger, opener=opener)
        self.assertFalse(os.path.exists(self.ledger))

    def test_load_env_does_not_override(self):
        path = os.path.join(self.tmp, "env")
        with open(path, "w") as fh:
            fh.write('# comment\nOPENROUTER_MODEL="from/file"\nexport OPENROUTER_API_KEY=k\nOTHER=1\n')
        with mock.patch.dict(os.environ, {"OPENROUTER_MODEL": "from/env"}, clear=True):
            llm.load_env(path)
            self.assertEqual(os.environ["OPENROUTER_MODEL"], "from/env")
            self.assertEqual(os.environ["OPENROUTER_API_KEY"], "k")
            self.assertNotIn("OTHER", os.environ)


if __name__ == "__main__":
    unittest.main()
