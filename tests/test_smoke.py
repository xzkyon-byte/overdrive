import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import cli, specs
from overdrive.client import GraphClient
from overdrive.config import ConfigError, load_settings, require_live_credentials
from overdrive.queue import Ledger, TaskRunner, build_plan


class PayloadTests(unittest.TestCase):
    def test_defaults_are_paused(self):
        self.assertEqual(specs.campaign_payload("c")["status"], "PAUSED")
        self.assertEqual(specs.ad_payload("a", adset_id="1", creative_id="2")["status"], "PAUSED")

    def test_none_and_empty_fields_dropped(self):
        payload = specs.adset_payload("s", campaign_id="123", daily_budget=1000)
        self.assertNotIn("bid_amount", payload)
        self.assertNotIn("end_time", payload)
        self.assertEqual(payload["daily_budget"], 1000)

    def test_targeting_conversion(self):
        self.assertEqual(specs.targeting(countries=["US"], age_min=18),
                         {"geo_locations": {"countries": ["US"]}, "age_min": 18})

    def test_extra_fields_pass_through(self):
        payload = specs.campaign_payload("c", extra={"buying_type": "AUCTION"})
        self.assertEqual(payload["buying_type"], "AUCTION")


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings(ROOT / "config.example.json")
        doc = json.loads((ROOT / "tasks.example.json").read_text(encoding="utf-8"))
        self.plans = build_plan(self.settings, doc)
        self.doc = doc

    def test_plan_shape(self):
        self.assertEqual(len(self.plans), 2)
        self.assertEqual(sum(len(p.units) for p in self.plans), 3)
        self.assertIn("<campaign_id>", self.plans[0].units[0].adset["campaign_id"])

    def test_defaults_merge_and_override(self):
        self.assertEqual(self.plans[0].campaign["objective"], "OUTCOME_SALES")
        self.assertEqual(self.plans[1].campaign["objective"], "OUTCOME_AWARENESS")

    def test_dry_run_never_sends_requests(self):
        client = GraphClient(self.settings, live=False)
        runner = TaskRunner(self.settings, client, Ledger("", enabled=False))
        results = runner.run(self.plans)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(not r.get("failures") for r in results))
        self.assertTrue(all("dry_run" in json.dumps(r) or "dry_" in json.dumps(r) for r in results))
        self.assertEqual(len(client.calls), 11)
        self.assertTrue(all(isinstance(c.params, dict) for c in client.calls))
        self.assertNotIn("access_token", json.dumps([c.as_dict() for c in client.calls]))

    def test_live_requires_real_token(self):
        with self.assertRaises(ConfigError):
            require_live_credentials(self.settings)


class CliTests(unittest.TestCase):
    def test_doctor_and_preview(self):
        rc = cli.main(["doctor", "--config", str(ROOT / "config.example.json")])
        self.assertEqual(rc, 0)

    def test_live_flag_refused_without_credentials(self):
        rc = cli.main(["--live", "me", "--config", str(ROOT / "config.example.json")])
        self.assertEqual(rc, 1)

    def test_env_override(self):
        import os
        old = os.environ.get("FB_AD_ACCOUNT_ID")
        os.environ["FB_AD_ACCOUNT_ID"] = "987654321"
        try:
            self.assertEqual(load_settings().account_id, "act_987654321")
        finally:
            if old is None:
                del os.environ["FB_AD_ACCOUNT_ID"]
            else:
                os.environ["FB_AD_ACCOUNT_ID"] = old


if __name__ == "__main__":
    unittest.main()
