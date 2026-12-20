import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import fatigue, signals
from overdrive.appstore import LocalStore
from overdrive.config import Settings


class ConfigAuditTests(unittest.TestCase):
    def test_normalize_keeps_only_booleans(self):
        raw = {"dataset_id": " 123 ", "events": [
            {"name": "Purchase", "action_source": "website", "event_id_shared": True,
             "user_data": {"em": True, "fbc": False, "em_value": "someone@example.com"}},
            {"name": ""}, "bad",
        ]}
        cfg = signals.normalize_config(raw)
        self.assertEqual(cfg["dataset_id"], "123")
        self.assertEqual(len(cfg["events"]), 1)
        ev = cfg["events"][0]
        self.assertTrue(ev["user_data"]["em"])
        self.assertNotIn("em_value", ev["user_data"])

    def test_offline_checklist_flags_missing_required_and_no_fake_score(self):
        result = signals.audit_config({"dataset_id": "123", "events": [
            {"name": "Purchase", "action_source": "website", "event_id_shared": False,
             "test_event_code": "TEST1234", "user_data": {}}]})
        ids = {c["id"]: c for c in result["checks"]}
        self.assertEqual(ids["e1.event_source_url"]["status"], "fail")
        self.assertEqual(ids["e1.client_user_agent"]["status"], "fail")
        self.assertEqual(ids["e1.dedup"]["status"], "fail")
        self.assertEqual(ids["e1.test_code"]["status"], "warn")
        self.assertEqual(ids["e1.em"]["status"], "warn")
        self.assertEqual(result["emq"]["status"], "unavailable")
        self.assertIsNone(result["emq"].get("score"))

    def test_dry_run_never_calls_api(self):
        with patch.object(signals, "make_client") as mock_client:
            result = signals.audit_online(Settings(), "123", live=False)
        self.assertFalse(result["available"])
        self.assertTrue(result["dry_run"])
        mock_client.assert_not_called()

    def test_online_parses_real_emq_and_missing_stays_unavailable(self):
        payload = {"web": [{
            "event_name": "Purchase",
            "event_match_quality": {
                "composite_score": 4.1,
                "match_key_feedback": [
                    {"identifier": "email", "coverage": {"percentage": 100}},
                    {"identifier": "click_id", "coverage": {"percentage": 12}},
                ],
            },
            "event_coverage": {"percentage": 40, "goal_percentage": 75},
            "data_freshness": {"upload_frequency": "hourly"},
        }, {
            "event_name": "Lead", "event_match_quality": {},
        }]}
        fake = type("Fake", (), {"get_dataset_quality": lambda *a, **k: payload})()
        with patch.object(signals, "require_live_credentials"), \
             patch.object(signals, "make_client", return_value=fake):
            result = signals.audit_online(Settings(access_token="x"), "123", live=True)
        self.assertTrue(result["available"])
        purchase, lead = result["events"]
        self.assertEqual(purchase["emq"]["score"], 4.1)
        self.assertEqual(purchase["emq"]["status"], "warn")
        self.assertEqual(purchase["event_coverage"]["status"], "warn")
        self.assertEqual(purchase["data_freshness"]["status"], "warn")
        self.assertTrue(any("click_id" in r for r in purchase["recommendations"]))
        self.assertEqual(lead["emq"]["status"], "unavailable")
        self.assertIsNone(lead["emq"]["score"])


class FatigueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _add_days(self, *, start, days, spend, conv, impr, reach, clicks):
        from datetime import date, timedelta
        for i in range(days):
            day = (start + timedelta(days=i)).isoformat()
            self.store.upsert_insight({
                "account_id": "act_x", "date": day, "level": "ad",
                "entity_id": "ad_1", "entity_name": "素材 A",
                "spend": spend, "impressions": impr, "clicks": clicks,
                "conversions": conv, "revenue": conv * 30, "currency": "USD",
                "reach": reach, "frequency": 0, "cpm": 0,
            })

    def test_official_fatigue_at_double_cpa(self):
        from datetime import date
        self._add_days(start=date(2026, 1, 1), days=7, spend=100, conv=10,
                       impr=10000, reach=5000, clicks=200)
        self._add_days(start=date(2026, 1, 8), days=7, spend=100, conv=2,
                       impr=10000, reach=2000, clicks=100)
        data = fatigue.analyze(self.store, days=14)
        item = data["items"][0]
        self.assertEqual(item["official_status"], "fatigue")
        self.assertEqual(item["cpa_ratio"], 5.0)
        self.assertEqual(item["diagnosis"], "creative_fatigue")
        self.assertEqual(item["auto_action"], "none")
        self.assertTrue(item["heuristics"]["ctr_drop_ge_20"])
        self.assertIn("实质不同", " ".join(item["recommendations"]))

    def test_auction_pressure_not_treated_as_fatigue(self):
        from datetime import date
        self._add_days(start=date(2026, 1, 1), days=7, spend=100, conv=10,
                       impr=10000, reach=5000, clicks=200)
        self._add_days(start=date(2026, 1, 8), days=7, spend=130, conv=11,
                       impr=10000, reach=5000, clicks=200)
        item = fatigue.analyze(self.store, days=14)["items"][0]
        # 成本比 1.18 → 官方近似口径为 limited，但诊断必须区分于素材疲劳
        self.assertEqual(item["official_status"], "limited")
        self.assertEqual(item["diagnosis"], "auction_pressure")
        self.assertNotIn("实质不同", " ".join(item["recommendations"]))

    def test_missing_baseline_and_reach_are_unavailable_not_zero(self):
        from datetime import date
        self._add_days(start=date(2026, 1, 8), days=7, spend=100, conv=5,
                       impr=10000, reach=0, clicks=200)
        data = fatigue.analyze(self.store, days=14)
        item = data["items"][0]
        self.assertFalse(item["baseline_available"])
        self.assertEqual(item["official_status"], "unavailable")
        self.assertIsNone(item["current"]["frequency"])
        self.assertIsNone(item["cpa_ratio"])
        self.assertEqual(data["data_quality"]["missing_frequency"], 1)

    def test_no_rows_is_safe(self):
        data = fatigue.analyze(self.store)
        self.assertEqual(data["summary"]["total"], 0)
        self.assertEqual(data["auto_action"], "none")


if __name__ == "__main__":
    unittest.main()
