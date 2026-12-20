import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import meta
from overdrive.config import load_settings
from overdrive.form import form_to_task
from overdrive.queue import build_plan


def base_form(**over):
    form = {
        "name": "adv", "account_id": "act_1", "page_id": "999",
        "objective": "OUTCOME_LEADS", "spend_cap": 50000,
        "special_ad_categories": ["FINANCIAL_PRODUCTS_SERVICES"],
        "billing_event": "LINK_CLICKS",
        "budget": {
            "strategy": "adset", "budget_type": "lifetime", "adset_budget": 20000,
            "bid_strategy": "LOWEST_COST_WITHOUT_CAP", "pacing_type": "standard",
            "start_time": "2026-12-18T00:00:00+0800", "end_time": "2026-12-25T00:00:00+0800",
            "adset_schedule": {"days": [1, 2, 3, 4, 5], "start_minute": 540, "end_minute": 1260},
            "frequency_max": 3, "frequency_interval_days": 7,
        },
        "optimization": {
            "performance_goal": "MAXIMIZE_CONVERSIONS", "optimization_goal": "LEAD_GENERATION",
            "pixel_id": "555", "conversion_event": "PURCHASE",
            "attribution_spec": [
                {"event_type": "CLICK_THROUGH", "window_days": 7},
                {"event_type": "VIEW_THROUGH", "window_days": 1},
            ],
        },
        "targeting": {
            "countries": ["US"], "excluded_countries": ["CA"],
            "custom_audiences": [{"id": "600111", "name": "买量包"}],
            "excluded_custom_audiences": [{"id": "600222"}],
            "interests": [{"id": "6003107902433", "name": "戏剧"}],
            "behaviors": [{"id": "6002714895372"}],
            "advantage_audience": "off",
            "publisher_platforms": ["facebook"], "positions": {"facebook": ["feed"]},
        },
        "creatives": [{"type": "image", "path": "C:/tmp/a.png", "link": "https://x.com",
                       "instagram_user_id": "178414000"}],
    }
    form.update(over)
    return form


class ExtendedFormPlanTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings(ROOT / "config.example.json")

    def test_extended_payload_fields(self):
        task = form_to_task(base_form())
        plan = build_plan(self.settings, {"tasks": [task]})[0]
        self.assertEqual(plan.campaign["objective"], "OUTCOME_LEADS")
        self.assertEqual(plan.campaign["special_ad_categories"], ["FINANCIAL_PRODUCTS_SERVICES"])
        self.assertEqual(plan.campaign["spend_cap"], 50000)
        adset = plan.units[0].adset
        self.assertEqual(adset["lifetime_budget"], 20000)
        self.assertNotIn("daily_budget", adset)
        self.assertEqual(adset["billing_event"], "LINK_CLICKS")
        self.assertEqual(adset["optimization_goal"], "LEAD_GENERATION")
        self.assertEqual(adset["pacing_type"], ["day_parting"])
        self.assertEqual(adset["adset_schedule"], [{"days": [1, 2, 3, 4, 5], "start_minute": 540, "end_minute": 1260}])
        self.assertEqual(adset["frequency_control_specs"], [{"event": "IMPRESSIONS", "interval_days": 7, "max_frequency": 3, "type": "CAP"}])
        self.assertEqual(len(adset["attribution_spec"]), 2)
        t = adset["targeting"]
        self.assertEqual(t["excluded_geo_locations"], {"countries": ["CA"]})
        self.assertEqual(t["custom_audiences"], [{"id": 600111}])
        self.assertEqual(t["excluded_custom_audiences"], [{"id": 600222}])
        self.assertEqual(t["interests"], [{"id": 6003107902433, "name": "戏剧"}])
        self.assertEqual(t["behaviors"], [{"id": 6002714895372}])
        self.assertEqual(t["targeting_automation"], {"advantage_audience": 0})
        self.assertEqual(plan.units[0].creative["object_story_spec"]["instagram_user_id"], "178414000")

    def test_campaign_lifetime_budget_uses_stop_time(self):
        form = base_form(budget={"strategy": "campaign", "budget_type": "lifetime", "campaign_budget": 500000,
                                 "start_time": "2026-12-18T00:00:00+0800", "end_time": "2026-12-25T00:00:00+0800"})
        plan = build_plan(self.settings, {"tasks": [form_to_task(form)]})[0]
        c = plan.campaign
        self.assertEqual(c["lifetime_budget"], 500000)
        self.assertNotIn("daily_budget", c)
        self.assertEqual(c["stop_time"], "2026-12-25T00:00:00+0800")
        self.assertNotIn("daily_budget", plan.units[0].adset)

    def test_validation_rules(self):
        with self.assertRaises(ValueError):
            form_to_task(base_form(budget={"strategy": "adset", "budget_type": "daily", "adset_budget": 100,
                                           "adset_schedule": {"days": [1], "start_minute": 540, "end_minute": 720}}))
        with self.assertRaises(ValueError):
            form_to_task(base_form(budget={"strategy": "adset", "budget_type": "lifetime", "adset_budget": 100,
                                           "adset_schedule": {"days": [1], "start_minute": 540, "end_minute": 720}}))
        with self.assertRaises(ValueError):
            form_to_task(base_form(targeting={"countries": ["US"], "custom_audiences": [{"id": "600111"}],
                                              "excluded_custom_audiences": [{"id": "600111"}]}))
        with self.assertRaises(ValueError):
            form_to_task(base_form(targeting={"countries": ["US"], "excluded_countries": ["CAN"]}))
        with self.assertRaises(ValueError):
            form_to_task(base_form(budget={"strategy": "adset", "budget_type": "daily", "adset_budget": 100,
                                           "frequency_max": 3}))

    def test_pixel_required_only_for_pixel_goals(self):
        form = base_form()
        form["optimization"] = {"optimization_goal": "LINK_CLICKS", "pixel_id": ""}
        task = form_to_task(form)
        self.assertEqual(task["optimization"]["optimization_goal"], "LINK_CLICKS")
        form["optimization"] = {"optimization_goal": "OFFSITE_CONVERSIONS", "pixel_id": ""}
        with self.assertRaises(ValueError):
            form_to_task(form)
        form["optimization"] = {"optimization_goal": "OFFSITE_CONVERSIONS", "pixel_id": "555"}
        self.assertEqual(form_to_task(form)["optimization"]["optimization_goal"], "OFFSITE_CONVERSIONS")

    def test_meta_options_exposed(self):
        data = meta.all_meta()
        for key in ("optimization_goals", "destination_types", "special_ad_categories",
                    "attribution_specs", "audience_subtypes"):
            self.assertIn(key, data)
        self.assertGreaterEqual(len(data["optimization_goals"]), 15)
        self.assertIn("LOOKALIKE", data["audience_subtypes"])


if __name__ == "__main__":
    unittest.main()
