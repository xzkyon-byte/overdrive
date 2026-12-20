import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive.config import load_settings
from overdrive.form import form_to_task
from overdrive.jobs import JobManager
from overdrive.queue import build_plan


def sample_form(**overrides):
    form = {
        "name": "demo-form", "account_id": "act_123", "page_id": "999",
        "campaign_name": "测试系列", "campaign_selection": "new",
        "series_count": 2, "adset_count": 2, "objective": "OUTCOME_SALES",
        "billing_event": "IMPRESSIONS",
        "budget": {
            "strategy": "adset", "adset_budget": 1500, "adset_spend_limit": 5000,
            "bid_strategy": "LOWEST_COST_WITH_MIN_ROAS", "roas_target": 2.0,
            "pacing_type": "accelerated", "is_adset_budget_sharing_enabled": True,
        },
        "advertiser": {"is_add": True, "advertiser_id": "777"},
        "optimization": {"performance_goal": "MAXIMIZE_VALUE", "pixel_id": "555",
                         "conversion_event": "OTHER", "custom_event_name": "MyEvent"},
        "targeting": {
            "countries": ["US", "JP"], "device_platforms": "mobile", "user_os": "iOS",
            "age_range": [20, 50], "gender": "2", "locales": ["6", "20"],
            "publisher_platforms": ["facebook", "instagram"],
            "positions": {"facebook": ["feed", "story"], "instagram": ["stream"]},
            "excluded_positions": {"facebook": ["story"]},
        },
        "creatives": [
            {"type": "image", "path": "C:/tmp/a.png", "message": "文案A", "headline": "标题A",
             "description": "描述", "link": "https://example.com", "display_link": "example.com",
             "call_to_action": "LEARN_MORE", "url_tags": "utm_source=fb"},
            {"type": "video", "path": "C:/tmp/a.mp4", "message": "视频文案", "link": "https://example.com/v"},
            {"type": "post", "post_id": "123_456", "url_tags": "utm_source=post"},
        ],
    }
    form.update(overrides)
    return form


class FormConversionTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings(ROOT / "config.example.json")

    def test_missing_countries_rejected(self):
        form = sample_form()
        form["targeting"]["countries"] = []
        with self.assertRaises(ValueError):
            form_to_task(form)

    def test_image_needs_media(self):
        form = sample_form(creatives=[{"type": "image", "message": "x"}])
        with self.assertRaises(ValueError):
            form_to_task(form)

    def test_adset_budget_and_roas_and_pacing(self):
        task = form_to_task(sample_form())
        self.assertEqual(task["budget"]["adset_budget"], 1500)
        # accelerated pacing clears spend limit
        self.assertIsNone(task["budget"].get("adset_spend_limit"))
        self.assertEqual(task["budget"]["roas_target"], 2.0)


class RichPlanTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings(ROOT / "config.example.json")
        self.plans = build_plan(self.settings, {"tasks": [form_to_task(sample_form())]})

    def test_series_and_adset_and_creatives(self):
        self.assertEqual(len(self.plans), 2)
        self.assertEqual([len(p.units) for p in self.plans], [6, 6])
        self.assertEqual(self.plans[0].campaign["name"], "测试系列-01")
        self.assertIsNone(self.plans[0].campaign.get("daily_budget"))
        self.assertTrue(self.plans[0].campaign.get("is_adset_budget_sharing_enabled"))

    def test_targeting_and_promoted_object(self):
        adset = self.plans[0].units[0].adset
        t = adset["targeting"]
        self.assertEqual(t["geo_locations"]["countries"], ["US", "JP"])
        self.assertEqual(t["device_platforms"], ["mobile"])
        self.assertEqual(t["user_os"], ["iOS"])
        self.assertEqual(t["genders"], [2])
        self.assertEqual(t["locales"], [6, 20])
        self.assertEqual(t["facebook_positions"], ["feed"])  # story excluded
        self.assertEqual(t["instagram_positions"], ["stream"])
        self.assertEqual(adset["optimization_goal"], "VALUE")
        self.assertEqual(adset["daily_budget"], 1500)
        self.assertNotIn("daily_spend_cap", adset)
        self.assertEqual(adset["roas_average_floor"], 20000)
        self.assertEqual(adset["advertiser_id"], "777")
        self.assertEqual(adset["promoted_object"], {"pixel_id": "555", "custom_event_str": "MyEvent"})

    def test_creative_variants(self):
        img = self.plans[0].units[0].creative
        self.assertEqual(img["object_story_spec"]["link_data"]["name"], "标题A")
        self.assertEqual(img["object_story_spec"]["link_data"]["call_to_action"]["type"], "LEARN_MORE")
        self.assertEqual(img["url_tags"], "utm_source=fb")
        video = self.plans[0].units[1].creative
        self.assertIn("video_data", video["object_story_spec"])
        post = self.plans[0].units[2].creative
        self.assertEqual(post["object_story_id"], "123_456")

    def test_existing_campaign(self):
        form = sample_form(campaign_selection="existing", campaign_id="CAMP_1", series_count=1)
        plan = build_plan(self.settings, {"tasks": [form_to_task(form)]})[0]
        self.assertIsNone(plan.campaign)
        self.assertEqual(plan.existing_campaign_id, "CAMP_1")

    def test_campaign_budget_strategy(self):
        form = sample_form(series_count=1, budget={"strategy": "campaign", "campaign_budget": 5000})
        plan = build_plan(self.settings, {"tasks": [form_to_task(form)]})[0]
        self.assertEqual(plan.campaign["daily_budget"], 5000)
        self.assertNotIn("daily_budget", plan.units[0].adset)


class JobManagerTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings(ROOT / "config.example.json")
        self.manager = JobManager()

    def _wait(self, job_id, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = self.manager.get(job_id)
            if job["status"] in ("success", "failed"):
                return job
            time.sleep(0.02)
        self.fail("job did not finish in time")

    def test_dry_run_job_success(self):
        doc = {"tasks": [form_to_task(sample_form(series_count=1, adset_count=1))]}
        job = self.manager.start(self.settings, doc, live=False)
        done = self._wait(job["id"])
        self.assertEqual(done["status"], "success")
        self.assertEqual(done["progress"], 100)
        self.assertEqual((done["success"], done["failed"], done["total"]), (3, 0, 3))
        self.assertTrue(done["finished_at"])
        self.assertEqual(len(done["results"]), 1)
        self.assertTrue(self.manager.list(brief=True)[0]["name"])

    def test_failed_job_reports_remark(self):
        task = form_to_task(sample_form(series_count=1, adset_count=1))
        task["account_id"] = ""  # forces runner failure when no fallback exists
        settings = load_settings(ROOT / "config.example.json")
        settings.account_id = ""
        job = self.manager.start(settings, {"tasks": [task]}, live=False)
        done = self._wait(job["id"])
        self.assertEqual(done["status"], "failed")
        self.assertTrue(done["remark"])

    def test_clear_removes_finished(self):
        doc = {"tasks": [form_to_task(sample_form(series_count=1, adset_count=1))]}
        job = self.manager.start(self.settings, doc, live=False)
        self._wait(job["id"])
        cleared = self.manager.clear()
        self.assertEqual(cleared, 1)
        self.assertEqual(self.manager.list(), [])


if __name__ == "__main__":
    unittest.main()
