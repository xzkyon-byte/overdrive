import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import creative, learning, reports, rules, safety
from overdrive.appstore import LocalStore
from overdrive.config import Settings


class GuardrailTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.tmp.name) / "t.db")
        self.settings = Settings()
        self.today = datetime.now().strftime("%Y-%m-%d")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _insight(self, eid="c1", level="campaign", spend=100, day=None):
        self.store.upsert_insight({
            "account_id": "act_1", "date": day or self.today, "level": level,
            "entity_id": eid, "entity_name": eid, "spend": spend,
            "impressions": 10000, "clicks": 300, "conversions": 10,
            "revenue": 400, "currency": "USD", "platform": "facebook",
        })

    def test_kill_switch_proposes_only(self):
        self._insight()
        result = safety.evaluate(self.store, {"account_id": "act_1", "daily_cap": 50})
        self.assertEqual(result["status"], "breach")
        self.assertEqual(len(result["proposals"]), 1)
        self.assertTrue(result["proposals"][0]["requires_approval"])
        self.assertEqual(result["auto_action"], "none")

    def test_kill_switch_missing_is_unavailable(self):
        result = safety.evaluate(self.store, {"daily_cap": 50})
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["spend"])

    def test_kill_switch_adset_cap(self):
        self._insight("a1", "adset", 120)
        result = safety.evaluate(self.store, {"adset_cap": 100})
        self.assertEqual(result["status"], "breach")
        self.assertTrue(any(b["scope"] == "adset" for b in result["breaches"]))

    def test_safety_config_roundtrip(self):
        cfg = safety.validate_config({"daily_cap": 100})
        self.store.save_safety_config("default", cfg)
        self.assertEqual(self.store.get_safety_config("default")["config"]["daily_cap"], 100)
        self.store.delete_safety_config("default")
        self.assertIsNone(self.store.get_safety_config("default"))

    def test_creative_duplicate_group(self):
        items = [
            {"name": "学生UGC-省钱", "concept": "学生", "hook": "省钱", "visual": "自拍", "format": "video"},
            {"name": "学生UGC-省钱v2", "concept": "学生", "hook": "省钱", "visual": "自拍", "format": "video"},
            {"name": "宝妈场景-带娃", "concept": "宝妈", "hook": "带娃", "visual": "厨房", "format": "video"},
        ]
        result = creative.check(items)
        self.assertEqual(len(result["groups"]), 1)
        self.assertEqual(len(result["groups"][0]["members"]), 2)
        self.assertIn("同一创意", result["basis"])

    def test_creative_distinct_concepts(self):
        items = [
            {"name": "A", "concept": "价格", "hook": "省钱", "tags": ["ugc", "学生"]},
            {"name": "B", "concept": "品质", "hook": "耐用", "tags": ["专家", "厨房"]},
        ]
        self.assertEqual(creative.check(items)["groups"], [])

    def test_learning_budget_change(self):
        result = learning.review({"name": "t", "daily_budget": 150},
                                 baseline={"daily_budget": 100})
        self.assertTrue(result["significant_edit"])
        self.assertTrue(any("daily_budget 变化 50" in a["title"] for a in result["advisories"]))

    def test_learning_sensitive_field(self):
        result = learning.review({"targeting": {"age_min": 25}},
                                 baseline={"targeting": {"age_min": 18}})
        self.assertTrue(result["learning_reset_risk"])
        self.assertTrue(any("定向" in a["title"] for a in result["advisories"]))

    def test_learning_new_task_no_baseline(self):
        result = learning.review({"name": "new"})
        self.assertFalse(result["significant_edit"])
        self.assertFalse(result["baseline_available"])
        self.assertTrue(any("学习期" in a["title"] for a in result["advisories"]))

    def test_rule_schedule_skip(self):
        cfg = rules.validate_config({
            "schedule": {"days": [], "start_hour": 0, "end_hour": 24, "mode": "skip"},
            "action": {"type": "pause"},
        })
        rule = self.store.add_rule("r", cfg)
        self.assertTrue(rules._in_schedule(cfg["schedule"], datetime(2026, 12, 17, 10, 0)))
        self.assertFalse(rules._in_schedule(
            {"days": [0], "start_hour": 0, "end_hour": 24}, datetime(2026, 12, 17, 10, 0)))
        result = rules.evaluate_rule(self.store, rule, self.settings)
        self.assertEqual(result["summary"]["evaluated"], 0)

    def test_rule_schedule_notify_only(self):
        self._insight(spend=999)
        # 排期窗口必须避开“当前小时”，否则午夜前后跑测试会被判定为窗口内（原固定 0–1 点会偶发失败）
        start = (datetime.now().hour + 2) % 24
        end = start + 1
        if end > 24:
            start, end = 0, 1
        cfg = rules.validate_config({
            "schedule": {"days": [], "start_hour": start, "end_hour": end, "mode": "notify_only"},
            "conditions": [{"metric": "spend", "operator": ">=", "value": 1}],
            "action": {"type": "pause"}, "dry_run": True,
        })
        rule = self.store.add_rule("r2", cfg)
        result = rules.evaluate_rule(self.store, rule, self.settings)
        self.assertEqual(result["action"]["type"], "notify")
        self.assertTrue(all(r["action"] == "notify" for r in result["runs"]))

    def test_trend_missing_frequency_unavailable(self):
        for i in range(4):
            self._insight(spend=100 + i * 10, day=(datetime.now() - __import__("datetime").timedelta(days=3 - i)).strftime("%Y-%m-%d"))
        data = reports.trend(self.store, account_id="act_1", days=7)
        self.assertEqual(len(data["series"]), 4)
        self.assertTrue(all(s["frequency"] is None for s in data["series"]))
        self.assertTrue(all(s["cpa"] is not None for s in data["series"]))

    def test_trend_fatigue_warning(self):
        from datetime import timedelta
        base = datetime.now().date()
        for i, spend in enumerate([100, 100, 100, 600]):
            self._insight(spend=spend, day=(base - timedelta(days=3 - i)).isoformat())
        data = reports.trend(self.store, account_id="act_1", days=7)
        self.assertTrue(any(w["title"] == "疑似创意疲劳" for w in data["warnings"]))


if __name__ == "__main__":
    unittest.main()
