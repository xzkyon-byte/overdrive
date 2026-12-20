import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import growth, rules, targets
from overdrive.appstore import LocalStore
from overdrive.config import Settings


class TargetDerivationTests(unittest.TestCase):
    def test_break_even_and_target(self):
        d = targets.derive({"aov": 100, "gross_margin": 0.5, "target_roas": 2.5})
        self.assertTrue(d["available"])
        self.assertEqual(d["break_even_roas"], 2.0)
        self.assertEqual(d["break_even_cpa"], 50.0)
        self.assertEqual(d["target_cpa"], 40.0)
        self.assertTrue(d["target_feasible"])

    def test_infeasible_target_warns(self):
        d = targets.derive({"aov": 100, "gross_margin": 0.5, "target_roas": 1.5})
        self.assertFalse(d["target_feasible"])
        self.assertIn("亏损", d["warning"])

    def test_missing_is_unavailable_not_zero(self):
        d = targets.derive({})
        self.assertFalse(d["available"])
        self.assertIsNone(d["target_cpa"])
        self.assertIsNone(d["break_even_roas"])

    def test_invalid_margin(self):
        with self.assertRaises(ValueError):
            targets.validate_target({"aov": 100, "gross_margin": 1.5})

    def test_resolve_threshold_ref(self):
        goal = {"aov": 100, "gross_margin": 0.5}
        r = targets.resolve_threshold({"value_ref": "@target_cpa"}, goal)
        self.assertTrue(r["available"])
        self.assertEqual(r["value"], 50.0)
        r2 = targets.resolve_threshold({"value_ref": "@unknown"}, goal)
        self.assertFalse(r2["available"])

    def test_budget_guidance(self):
        g = targets.budget_guidance(weekly_budget=5000, target_cpa=50)
        self.assertEqual(g["max_adsets"], 2)
        self.assertEqual(g["per_adset_daily"], 357.14)


class RuleEngineUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.tmp.name) / "t.db")
        self.settings = Settings()

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _rule(self, config, name="r", dry_run=True):
        cfg = rules.validate_config(config)
        cfg["dry_run"] = dry_run
        return self.store.add_rule(name, cfg)

    def test_multi_condition_and(self):
        self.store.save_goal("", {"aov": 100, "gross_margin": 0.5})
        day = datetime.now().strftime("%Y-%m-%d")
        for i in range(2):
            self.store.upsert_insight({
                "account_id": "act_1", "date": day, "level": "campaign",
                "entity_id": f"c{i}", "entity_name": f"C{i}", "spend": 200,
                "impressions": 10000, "clicks": 400, "conversions": 0, "revenue": 0,
                "platform": "facebook",
            })
        rule = self._rule({
            "conditions": [
                {"metric": "spend", "operator": ">=", "value_ref": "@target_cpa"},
                {"metric": "conversions", "operator": "==", "value": 0},
            ],
            "action": {"type": "pause"}, "dry_run": True,
        })
        result = rules.evaluate_rule(self.store, rule, self.settings)
        self.assertEqual(result["summary"]["matched"], 2)
        self.assertEqual(result["runs"][0]["result"], "proposed")

    def test_missing_goal_ref_reports_issue(self):
        day = datetime.now().strftime("%Y-%m-%d")
        self.store.upsert_insight({
            "account_id": "act_1", "date": day, "level": "campaign",
            "entity_id": "c1", "spend": 100, "impressions": 1000, "clicks": 10,
            "conversions": 1, "revenue": 100, "platform": "facebook",
        })
        rule = self._rule({"conditions": [
            {"metric": "spend", "operator": ">=", "value_ref": "@target_cpa"},
        ]})
        result = rules.evaluate_rule(self.store, rule, self.settings)
        self.assertEqual(result["summary"]["acted"], 0)
        self.assertTrue(result["issues"])
        self.assertIn("未配置投放目标", result["issues"][0])

    def test_cbo_cost_guard(self):
        with self.assertRaises(ValueError) as ctx:
            rules.validate_config({
                "scope": {"cbo": True},
                "conditions": [{"metric": "cpa", "operator": ">", "value": 50}],
                "action": {"type": "pause"},
            })
        self.assertIn("CBO", str(ctx.exception))

    def test_cbo_non_cost_allowed(self):
        cfg = rules.validate_config({
            "scope": {"cbo": True},
            "conditions": [{"metric": "impressions", "operator": ">", "value": 100}],
            "action": {"type": "notify"},
        })
        self.assertEqual(cfg["action"]["type"], "notify")

    def test_frequency_metric(self):
        day = datetime.now().strftime("%Y-%m-%d")
        self.store.upsert_insight({
            "account_id": "act_1", "date": day, "level": "campaign",
            "entity_id": "c1", "spend": 10, "impressions": 1000, "reach": 200,
            "frequency": 5.0, "clicks": 10, "conversions": 1, "revenue": 20,
            "platform": "facebook",
        })
        rule = self._rule({"conditions": [
            {"metric": "frequency", "operator": ">", "value": 3},
        ], "action": {"type": "notify"}})
        result = rules.evaluate_rule(self.store, rule, self.settings)
        self.assertEqual(result["summary"]["matched"], 1)

    def test_scale_budget_requires_current_budget(self):
        day = datetime.now().strftime("%Y-%m-%d")
        self.store.upsert_insight({
            "account_id": "act_1", "date": day, "level": "campaign",
            "entity_id": "c1", "spend": 10, "impressions": 1000, "clicks": 10,
            "conversions": 5, "revenue": 100, "platform": "facebook",
        })
        rule = self._rule({"conditions": [
            {"metric": "conversions", "operator": ">=", "value": 3},
        ], "action": {"type": "scale_budget", "value": 15, "max_daily_budget": 500}}, dry_run=False)
        result = rules.evaluate_rule(self.store, rule, self.settings, live=False)
        self.assertEqual(result["runs"][0]["result"], "failed")
        self.assertIn("daily_budget", result["runs"][0]["note"])


class GrowthPlannerTests(unittest.TestCase):
    def test_test_plan(self):
        plan = growth.plan_test({
            "account_id": "act_1", "weekly_budget": 3000, "target_cpa": 30,
            "concepts": ["UGC-学生", "UGC-宝妈", "图文-价格"],
        })
        self.assertEqual(len(plan["units"]), 3)
        self.assertTrue(all(u["status"] == "PAUSED" for u in plan["units"]))
        self.assertEqual(plan["summary"]["read_threshold_spend"], 90.0)
        self.assertTrue(plan["warnings"])

    def test_test_plan_rejects_duplicates(self):
        with self.assertRaises(ValueError):
            growth.plan_test({"weekly_budget": 1000, "target_cpa": 20,
                              "concepts": ["a", "a"]})

    def test_scale_plan(self):
        plan = growth.plan_scale({
            "account_id": "act_1", "winner": {"adset_id": "adset_1", "post_id": "post_9"},
            "current_daily_budget": 100, "step_percent": 20, "hard_cap": 150,
        })
        self.assertEqual(plan["summary"]["new_daily_budget"], 120.0)
        self.assertEqual(plan["steps"][0]["status"], "PAUSED")
        self.assertEqual(plan["steps"][2]["post_id"], "post_9")

    def test_scale_plan_cap(self):
        plan = growth.plan_scale({
            "winner": {"adset_id": "a"}, "current_daily_budget": 100,
            "step_percent": 30, "hard_cap": 110,
        })
        self.assertEqual(plan["summary"]["new_daily_budget"], 110.0)
        self.assertTrue(plan["warnings"])


if __name__ == "__main__":
    unittest.main()
