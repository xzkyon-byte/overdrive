import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import errors, reports, rules, vault
from overdrive.appstore import LocalStore
from overdrive.client import GraphAPIError
from overdrive.config import load_settings
from overdrive.form import form_to_task
from overdrive.jobs import JobManager
from overdrive.queue import TaskRunner, build_plan
from overdrive.storage import JobStore
from tests.test_form import sample_form


class FakeClient:
    live = False

    def __init__(self, fail_times=0):
        self.fail_times = fail_times
        self.calls = {"campaign": 0}

    def create_campaign(self, account, payload):
        self.calls["campaign"] += 1
        if self.calls["campaign"] <= self.fail_times:
            info = errors.ClassifiedError(errors.RATE_LIMIT, "接口调用频率超限", "稍后重试", True)
            raise GraphAPIError("rate limit", info=info)
        return {"id": "C1"}

    def create_adset(self, account, payload):
        return {"id": "S1"}

    def create_creative(self, account, payload):
        return {"id": "R1"}

    def create_ad(self, account, payload):
        return {"id": "A1"}


class VaultTests(unittest.TestCase):
    def test_roundtrip(self):
        token = "EAAB-test-token-1234567890"
        enc = vault.protect(token)
        self.assertNotEqual(enc, token)
        self.assertIn(vault.scheme(enc), ("dpapi", "base64"))
        self.assertEqual(vault.unprotect(enc), token)
        self.assertEqual(vault.protect(""), "")
        self.assertEqual(vault.unprotect(""), "")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.tmp.name) / "app.db")

    def tearDown(self):
        self.store.close()
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def test_assets_cache_templates_audit(self):
        a = self.store.add_asset(kind="image", filename="a.png", stored_name="x_a.png",
                                 md5="abc", size=10, path="/tmp/a.png", language="en", tags="drama1")
        self.assertEqual(self.store.list_assets()[0]["md5"], "abc")
        self.store.update_asset(a["id"], language="th", tags="drama2")
        self.assertEqual(self.store.get_asset(a["id"])["language"], "th")
        self.store.cache_put("act_1", "abc", "image", "hash_1")
        self.assertEqual(self.store.cache_get("act_1", "abc", "image")["remote_id"], "hash_1")
        self.assertIsNone(self.store.cache_get("act_2", "abc", "image"))
        t = self.store.save_template("tpl1", {"name": "x"})
        self.assertEqual(t["name"], "tpl1")
        self.assertEqual(self.store.list_templates()[0]["config"]["name"], "x")
        self.store.save_template("tpl1", {"name": "y"})
        self.assertEqual(len(self.store.list_templates()), 1)
        self.store.delete_template(t["id"])
        self.assertEqual(self.store.list_templates(), [])
        self.store.audit("test", "obj", 1, {"k": "v"})
        self.assertEqual(self.store.list_audit()[0]["action"], "test")
        self.store.delete_asset(a["id"])
        self.assertIsNone(self.store.get_asset(a["id"]))


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.tmp.name) / "app.db")
        self.written = reports.generate_demo_insights(self.store, ["act_a", "act_b"], days=5)

    def tearDown(self):
        self.store.close()
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def test_demo_rows_and_summary(self):
        self.assertGreater(self.written, 0)
        by_date = reports.summarize(self.store, group_by="date")
        self.assertEqual(len(by_date["rows"]), 5)
        self.assertGreater(by_date["totals"]["spend"], 0)
        self.assertGreater(by_date["totals"]["impressions"], 0)
        self.assertIsNotNone(by_date["rows"][0]["ctr"])
        by_campaign = reports.summarize(self.store, group_by="campaign")
        self.assertEqual(len(by_campaign["rows"]), 6)  # act_a 3 campaigns + act_b 3 campaigns
        by_account = reports.summarize(self.store, group_by="account")
        self.assertEqual(len(by_account["rows"]), 2)
        total_spend = round(sum(r["spend"] for r in by_campaign["rows"]), 2)
        self.assertAlmostEqual(total_spend, by_date["totals"]["spend"], places=2)
        csv_text = reports.csv_lines(by_campaign["rows"])
        self.assertIn("spend", csv_text.splitlines()[0])
        self.assertEqual(len(csv_text.strip().splitlines()), 7)


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.tmp.name) / "app.db")
        self.settings = load_settings(ROOT / "config.example.json")
        reports.generate_demo_insights(self.store, ["act_a", "act_b"], days=3)

    def tearDown(self):
        self.store.close()
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def _rule(self, **overrides):
        cfg = rules.validate_config({
            "scope": {"account_id": "", "level": "campaign"},
            "condition": {"metric": "spend", "operator": ">=", "value": 200},
            "guards": {"min_impressions": 0, "min_conversions": 0, "min_age_min": 0,
                       "grace_min": 0, "cooldown_min": 0, "max_actions_per_day": 20},
            "action": {"type": "pause", "value": 0},
            "dry_run": True,
        })
        cfg.update(overrides)
        return self.store.add_rule("test rule", cfg)

    def test_dry_run_proposes_without_calling_client(self):
        rule = self._rule()
        res = rules.evaluate_rule(self.store, rule, self.settings, live=False)
        self.assertEqual(res["summary"]["matched"], 2)
        self.assertEqual({r["result"] for r in res["runs"]}, {"proposed"})
        self.assertTrue(all(r["dry_run"] for r in res["runs"]))
        runs = self.store.list_rule_runs(rule_id=rule["id"])
        self.assertEqual(len(runs), 2)

    def test_min_conversions_guard_skips_zero_conversion_day(self):
        rule = self._rule()
        rule["config"]["guards"]["min_conversions"] = 1
        res = rules.evaluate_rule(self.store, rule, self.settings)
        self.assertEqual(res["runs"], [])
        self.assertEqual(len(res["skipped"]), 2)
        self.assertIn("转化", res["skipped"][0]["reason"])

    def test_simulated_action_cooldown_and_rollback(self):
        rule = self._rule(dry_run=False)
        cfg = dict(rule["config"]); cfg["guards"] = {**cfg["guards"], "cooldown_min": 60}
        self.store.delete_rule(rule["id"])
        rule = self.store.add_rule("cooldown rule", cfg)
        first = rules.evaluate_rule(self.store, rule, self.settings, live=False)
        self.assertEqual(len(first["runs"]), 2)
        self.assertEqual({r["result"] for r in first["runs"]}, {"simulated"})
        second = rules.evaluate_rule(self.store, rule, self.settings, live=False)
        self.assertEqual(second["runs"], [])
        self.assertTrue(all("冷却" in s["reason"] for s in second["skipped"]))
        rb = rules.rollback_run(self.store, self.settings, first["runs"][0]["id"], live=False)
        self.assertEqual(rb["action"], "rollback_pause")
        self.assertEqual(rb["result"], "simulated")
        self.assertEqual(rb["after"], {"status": "ACTIVE"})

    def test_daily_max_actions(self):
        rule = self._rule()
        cfg = dict(rule["config"]); cfg["guards"] = {**cfg["guards"], "max_actions_per_day": 1}
        self.store.delete_rule(rule["id"])
        rule = self.store.add_rule("cap rule", cfg)
        res = rules.evaluate_rule(self.store, rule, self.settings)
        self.assertEqual(len(res["runs"]), 1)
        self.assertEqual(len(res["skipped"]), 1)
        self.assertIn("上限", res["skipped"][0]["reason"])

    def test_validate_rejects_bad_config(self):
        with self.assertRaises(ValueError):
            rules.validate_config({"condition": {"metric": "unknown"}})
        with self.assertRaises(ValueError):
            rules.validate_config({"action": {"type": "update_budget", "value": 0}})


class RunnerFeatureTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings(ROOT / "config.example.json")
        self.settings.retry_base_delay = 0
        self.settings.max_attempts = 3
        self.settings.sub_task_concurrency = 1

    def test_retry_on_retryable_error(self):
        doc = {"tasks": [{"name": "retry-test", "account_id": "act_1", "page_id": "p",
                          "adset_count": 1, "daily_budget": 1000}]}
        runner = TaskRunner(self.settings, FakeClient(fail_times=2), None)
        results = runner.run(build_plan(self.settings, doc))
        self.assertEqual(results[0]["units"][0]["ad_id"], "A1")
        attempts = [r.get("attempts") for r in runner.records if r.get("step") == "retry-test/campaign" and r.get("status") == "ok"]
        self.assertEqual(attempts, [3])
        retrying = [r for r in runner.records if r.get("status") == "retrying"]
        self.assertEqual(len(retrying), 2)

    def test_cancel_skips_remaining_units(self):
        form = sample_form(series_count=1, adset_count=1, creatives=[
            {"type": "post", "post_id": "1_2"},
            {"type": "post", "post_id": "1_3"},
        ])
        plans = build_plan(self.settings, {"tasks": [form_to_task(form)]})
        cancelled = {"flag": False}

        def on_event(event):
            if event.get("type") == "unit_success":
                cancelled["flag"] = True

        runner = TaskRunner(self.settings, FakeClient(), None, on_event=on_event,
                            should_cancel=lambda: cancelled["flag"])
        results = runner.run(plans)
        self.assertEqual(len(results[0]["units"]), 1)
        self.assertEqual(results[0]["skipped"], [2])


if __name__ == "__main__":
    unittest.main()
