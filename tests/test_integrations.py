import hashlib
import hmac
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import auth
from overdrive.client import GraphClient, make_client
from overdrive.config import load_settings
from overdrive.form import form_to_task
from overdrive.queue import TaskRunner, build_plan
from overdrive.sdk_bridge import sdk_available
from tests.test_form import sample_form


class AuthTests(unittest.TestCase):
    def test_appsecret_proof(self):
        expected = hmac.new(b"secret", b"token", hashlib.sha256).hexdigest()
        self.assertEqual(auth.appsecret_proof("token", "secret"), expected)

    def test_oauth_dialog_url(self):
        url = auth.oauth_dialog_url("123", "https://example.com/cb", ["ads_management", "ads_read"], state="s1")
        self.assertIn("facebook.com/v24.0/dialog/oauth?", url)
        self.assertIn("client_id=123", url)
        self.assertIn("response_type=code", url)
        self.assertIn("ads_management", url)
        self.assertIn("state=s1", url)
        with self.assertRaises(ValueError):
            auth.oauth_dialog_url("", "x")

    def test_default_scopes(self):
        url = auth.oauth_dialog_url("1", "https://x/cb")
        for scope in ("ads_management", "ads_read", "pages_show_list", "business_management"):
            self.assertIn(scope, url)


class GraphClientExtendedTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings(ROOT / "config.example.json")
        self.settings.access_token = "EAAB-test-token"
        self.settings.app_secret = "app-secret-xyz"
        self.client = GraphClient(self.settings, live=False)

    def test_auth_params_include_proof(self):
        params = self.client._auth_params()
        self.assertEqual(params["access_token"], "EAAB-test-token")
        self.assertEqual(params["appsecret_proof"], auth.appsecret_proof("EAAB-test-token", "app-secret-xyz"))

    def test_dry_run_extended_endpoints(self):
        c = self.client
        self.assertTrue(c.get_pages()["dry_run"])
        self.assertTrue(c.get_permissions()["dry_run"])
        self.assertTrue(c.debug_token()["dry_run"])
        self.assertTrue(c.get_entity("123", fields="id,name")["dry_run"])
        self.assertEqual(c.list_campaigns("act_1"), [])
        self.assertEqual(c.list_adsets("act_1"), [])
        self.assertEqual(c.list_ads("act_1"), [])
        self.assertTrue(c.delete_entity("123")["dry_run"])
        self.assertTrue(c.copy_entity("123", rename_options={"rename_prefix": "copy_"})["dry_run"])
        self.assertTrue(c.get_ad_preview("456", "MOBILE_FEED_STANDARD")["dry_run"])
        self.assertTrue(c.search_ads_archive({"ad_reached_countries": ["US"], "search_terms": "drama"})["dry_run"])
        self.assertTrue(c.update_entity("123", {"name": "new"})["dry_run"])
        report = c.request_insights_report("act_1", since="2026-12-10", until="2026-12-16")
        self.assertTrue(report["dry_run"])
        status = c.get_insights_report("report_1")
        self.assertTrue(status["dry_run"])
        results = c.batch([
            {"method": "POST", "relative_url": "act_1/campaigns"},
            {"method": "POST", "relative_url": "act_1/adsets"},
        ])
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["code"], 200)
        # auth params (token / proof) are only attached at send time, never stored in call records
        for call in c.calls:
            self.assertNotIn("access_token", call.params)
            self.assertNotIn("appsecret_proof", call.params)

    def test_video_status_dry_run(self):
        self.assertEqual(self.client.get_video_status("V1")["video_status"], "ready")


class FakePagedClient(GraphClient):
    """Live client whose transport returns canned pages (no network)."""

    def __init__(self, settings):
        super().__init__(settings, live=True)
        self.seen = []
        self.pages = [
            {"data": [{
                "date_start": "2026-12-15", "campaign_id": "c1", "campaign_name": "A",
                "spend": "12.5", "impressions": "1000", "clicks": "20",
                "actions": [{"action_type": "purchase", "value": "2"}],
                "action_values": [{"action_type": "purchase", "value": "30"}],
                "account_currency": "USD",
            }], "paging": {"cursors": {"after": "A1"}, "next": "https://graph/next"}},
            {"data": [{
                "date_start": "2026-12-16", "campaign_id": "c1", "campaign_name": "A",
                "spend": "8", "impressions": "500", "clicks": "5", "account_currency": "USD",
            }], "paging": {"cursors": {"after": "A2"}, "next": "https://graph/next"}},
            {"data": [{
                "date_start": "2026-12-16", "campaign_id": "c2", "campaign_name": "B",
                "spend": "1", "impressions": "10", "clicks": "1", "account_currency": "USD",
            }]},
        ]

    def _request(self, method, path, params=None, **kwargs):
        self.seen.append(dict(params or {}))
        return self.pages[len(self.seen) - 1]


class PagingTests(unittest.TestCase):
    def test_get_insights_follows_cursors(self):
        settings = load_settings(ROOT / "config.example.json")
        client = FakePagedClient(settings)
        rows = client.get_insights("act_1", since="2026-12-15", until="2026-12-16", level="campaign")
        self.assertEqual(len(rows), 3)
        self.assertEqual(len(client.seen), 3)
        self.assertNotIn("after", client.seen[0])
        self.assertEqual(client.seen[1]["after"], "A1")
        self.assertEqual(client.seen[2]["after"], "A2")
        first = rows[0]
        self.assertEqual(first["date"], "2026-12-15")
        self.assertEqual(first["entity_id"], "c1")
        self.assertAlmostEqual(first["spend"], 12.5)
        self.assertEqual(first["conversions"], 2.0)
        self.assertEqual(first["revenue"], 30.0)
        self.assertEqual(first["level"], "campaign")

    def test_paged_get_respects_max_pages(self):
        settings = load_settings(ROOT / "config.example.json")
        client = FakePagedClient(settings)
        items = client.paged_get("/act_1/campaigns", {"limit": 100}, max_pages=2)
        self.assertEqual(len(items), 2)
        self.assertEqual(len(client.seen), 2)


class FactoryTests(unittest.TestCase):
    def test_dry_run_always_rest(self):
        settings = load_settings(ROOT / "config.example.json")
        settings.api_backend = "sdk"
        client = make_client(settings, live=False)
        self.assertIs(type(client), GraphClient)

    def test_sdk_backend_behavior(self):
        settings = load_settings(ROOT / "config.example.json")
        settings.api_backend = "sdk"
        settings.access_token = "token"
        if sdk_available():
            client = make_client(settings, live=True)
            self.assertEqual(client.backend, "sdk")
        else:
            with self.assertRaises(ImportError):
                make_client(settings, live=True)

    def test_invalid_backend(self):
        settings = load_settings(ROOT / "config.example.json")
        settings.api_backend = "unknown"
        with self.assertRaises(ValueError):
            make_client(settings, live=False)


class FakeLiveVideoClient:
    live = True

    def __init__(self):
        self.status_calls = 0
        self.creative_payload = None

    def create_campaign(self, account_id, payload):
        return {"id": "C1"}

    def upload_video(self, account_id, path):
        return {"id": "V1"}

    def get_video_status(self, video_id):
        self.status_calls += 1
        return {"video_status": "uploading" if self.status_calls == 1 else "ready"}

    def get_video_thumbnail(self, video_id):
        return {"picture": "https://cdn.example.com/cover.jpg"}

    def create_adset(self, account_id, payload):
        return {"id": "S1"}

    def create_creative(self, account_id, payload):
        self.creative_payload = payload
        return {"id": "R1"}

    def create_ad(self, account_id, payload):
        return {"id": "A1"}


class VideoFlowTests(unittest.TestCase):
    def test_video_waits_for_ready_before_creative(self):
        settings = load_settings(ROOT / "config.example.json")
        settings.retry_base_delay = 0
        settings.sub_task_concurrency = 1
        form = sample_form(series_count=1, adset_count=1, creatives=[{
            "type": "video", "path": "C:/tmp/clip.mp4", "message": "v",
            "link": "https://example.com/v", "call_to_action": "LEARN_MORE",
            "display_link": "example.com",
        }])
        plans = build_plan(settings, {"tasks": [form_to_task(form)]})
        fake = FakeLiveVideoClient()
        runner = TaskRunner(settings, fake, None)
        results = runner.run(plans)
        unit = results[0]["units"][0]
        self.assertEqual(unit["ad_id"], "A1")
        self.assertEqual(fake.status_calls, 2)
        video_data = fake.creative_payload["object_story_spec"]["video_data"]
        self.assertEqual(video_data["video_id"], "V1")
        self.assertEqual(video_data["image_url"], "https://cdn.example.com/cover.jpg")
        steps = [r for r in runner.records if str(r.get("step", "")).startswith("video_status/V1")]
        self.assertEqual(steps[-1]["status"], "ok")
        self.assertEqual(steps[-1]["checks"], 2)


if __name__ == "__main__":
    unittest.main()
