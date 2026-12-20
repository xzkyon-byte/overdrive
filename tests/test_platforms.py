import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import platforms, reports
from overdrive.appstore import LocalStore
from overdrive.config import load_settings


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.data_dir = self.base / "data"
        self.data_dir.mkdir()
        self.config_path = self.base / "config.json"
        self.config_path.write_text(json.dumps({
            "account_id": "act_123456", "page_id": "999000", "access_token": "",
        }), encoding="utf-8")
        self.vault_data = {}
        self.audits = []

        def get_settings():
            settings = load_settings(self.config_path)
            if self.vault_data.get("access_token"):
                settings.access_token = self.vault_data["access_token"]
            if self.vault_data.get("app_secret"):
                settings.app_secret = self.vault_data["app_secret"]
            return settings

        self.ctx = platforms.PlatformContext(
            data_dir=self.data_dir,
            config_path=self.config_path,
            get_settings=get_settings,
            read_vault=lambda: dict(self.vault_data),
            write_vault=lambda d: self.vault_data.update(d),
            audit=lambda action, obj="", oid="", detail=None: self.audits.append((action, obj, oid, detail)),
        )

    def tearDown(self):
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def _item(self, pid):
        return next(p for p in platforms.list_platforms(self.ctx)["platforms"] if p["id"] == pid)

    def test_registry_and_initial_states(self):
        data = platforms.list_platforms(self.ctx)
        ids = [p["id"] for p in data["platforms"]]
        self.assertEqual(ids, ["facebook", "tiktok", "google", "kwai", "taboola",
                               "outbrain", "microsoft", "apple"])
        fb = data["platforms"][0]
        # legacy config account bootstrapped as the first Meta account; token still missing
        self.assertEqual(fb["status"], "partial")
        self.assertEqual(fb["status_label"], "待配置凭据")
        self.assertIn("访问令牌 Access Token", fb["missing"])
        self.assertEqual(fb["accounts_count"], 1)
        self.assertEqual(fb["accounts"][0]["primary"], "act_123456")
        self.assertEqual(fb["accounts"][0]["name"], "默认账户")
        self.assertEqual(fb["accounts"][0]["fields"]["page_id"], "999000")
        self.assertTrue(fb["adapter_ready"])
        self.assertFalse(fb["live_ready"])
        for pid in ids[1:]:
            item = next(p for p in data["platforms"] if p["id"] == pid)
            self.assertEqual(item["status"], "unconfigured", pid)
            self.assertEqual(item["accounts_count"], 0, pid)
            self.assertTrue(item["adapter_ready"], pid)
            self.assertFalse(item["live_execution"], pid)
            self.assertFalse(item["live_ready"], pid)
            self.assertGreaterEqual(item["adapter_info"]["settings_count"], 24, pid)
        self.assertEqual(data["summary"]["total"], 8)
        self.assertEqual(data["summary"]["adapter_ready"], 8)
        self.assertEqual(data["summary"]["live_execution_ready"], 1)
        self.assertGreater(data["summary"]["settings_total"], 150)
        self.assertEqual(data["summary"]["connected"], 0)
        self.assertEqual(data["summary"]["partial"], 1)
        self.assertEqual(data["summary"]["accounts_total"], 1)
        tt = next(p for p in data["platforms"] if p["id"] == "tiktok")
        self.assertEqual([f["key"] for f in tt["fields"] if f["required"]], ["access_token"])
        self.assertEqual([f["key"] for f in tt["account_fields"] if f["required"]], ["advertiser_id"])
        self.assertTrue(next(f for f in tt["fields"] if f["key"] == "access_token")["secret"])

    def test_tiktok_credentials_and_multi_accounts(self):
        # channel credentials only -> still needs at least one account
        state = platforms.save_platform(self.ctx, "tiktok", {
            "access_token": "tt-secret-token-xyz", "api_version": "v1.3",
        })
        self.assertEqual(state["status"], "partial")
        self.assertEqual(state["status_label"], "待添加账户")
        self.assertEqual(state["missing"], ["投放账户"])
        self.assertNotIn("tt-secret-token-xyz", json.dumps(state, ensure_ascii=False))
        store_text = (self.data_dir / "platforms.json").read_text(encoding="utf-8")
        self.assertNotIn("tt-secret-token-xyz", store_text)
        self.assertEqual(self.vault_data["tiktok.access_token"], "tt-secret-token-xyz")

        a1 = platforms.add_account(self.ctx, "tiktok", {"name": "TK-北美", "advertiser_id": "7000000000000000001"})
        self.assertEqual(a1["account"]["name"], "TK-北美")
        self.assertTrue(a1["account"]["default"])
        self.assertEqual(a1["platform"]["status"], "connected")
        self.assertEqual(a1["platform"]["status_label"], "已连接 · 可干跑创建")
        self.assertFalse(a1["platform"]["live_ready"])
        self.assertEqual(a1["platform"]["accounts_count"], 1)
        a2 = platforms.add_account(self.ctx, "tiktok", {"name": "TK-东南亚", "advertiser_id": "7000000000000000002"})
        self.assertFalse(a2["account"]["default"])
        self.assertEqual(a2["platform"]["accounts_count"], 2)
        # duplicate external id rejected
        with self.assertRaises(platforms.PlatformError) as ctx_err:
            platforms.add_account(self.ctx, "tiktok", {"name": "重复", "advertiser_id": "7000000000000000001"})
        self.assertIn("该账户已存在", str(ctx_err.exception))
        # default switch
        d = platforms.default_account(self.ctx, "tiktok", a2["account"]["id"])
        self.assertTrue(d["account"]["default"])
        defaults = [a["id"] for a in d["platform"]["accounts"] if a["default"]]
        self.assertEqual(defaults, [a2["account"]["id"]])
        # update keeps untouched fields, validates merged fields
        u = platforms.update_account(self.ctx, "tiktok", a1["account"]["id"], {"name": "TK-北美02"})
        self.assertEqual(u["account"]["name"], "TK-北美02")
        self.assertEqual(u["account"]["fields"]["advertiser_id"], "7000000000000000001")
        # blank password keeps saved secret, credential update doesn't drop accounts
        state2 = platforms.save_platform(self.ctx, "tiktok", {"access_token": ""})
        self.assertEqual(state2["accounts_count"], 2)
        self.assertEqual(self.vault_data["tiktok.access_token"], "tt-secret-token-xyz")
        # delete account; deleting last -> back to needs-account
        platforms.delete_account(self.ctx, "tiktok", a2["account"]["id"])
        last = platforms.delete_account(self.ctx, "tiktok", a1["account"]["id"])
        self.assertEqual(last["platform"]["status"], "partial")
        self.assertEqual(last["platform"]["status_label"], "待添加账户")
        self.assertEqual([x[0] for x in self.audits if x[0].startswith("platform_account")],
                         ["platform_account_add", "platform_account_add",
                          "platform_account_default", "platform_account_update",
                          "platform_account_delete", "platform_account_delete"])

    def test_account_validation_errors(self):
        with self.assertRaises(platforms.PlatformError):
            platforms.save_platform(self.ctx, "nope", {})
        with self.assertRaises(platforms.PlatformError):
            platforms.save_platform(self.ctx, "tiktok", {"access_token": "x" * 600})
        with self.assertRaises(platforms.PlatformError):
            platforms.add_account(self.ctx, "tiktok", {"advertiser_id": "abc"})
        with self.assertRaises(platforms.PlatformError) as e:
            platforms.add_account(self.ctx, "tiktok", {"name": "缺 ID"})
        self.assertIn("必填", str(e.exception))
        with self.assertRaises(platforms.PlatformError):
            platforms.add_account(self.ctx, "google", {"customer_id": "12-34"})
        with self.assertRaises(platforms.PlatformError):
            platforms.get_platform(self.ctx, "unknown")
        with self.assertRaises(platforms.PlatformError):
            platforms.update_account(self.ctx, "tiktok", "nope", {"advertiser_id": "123456"})

    def test_google_credentials_and_account_local_check(self):
        state = platforms.save_platform(self.ctx, "google", {
            "developer_token": "dev-token-secret", "refresh_token": "refresh-secret",
            "client_id": "oauth-client", "client_secret": "oauth-secret",
        })
        self.assertEqual(state["status"], "partial")
        self.assertEqual(state["status_label"], "待添加账户")
        state = platforms.add_account(self.ctx, "google", {
            "name": "Google-US", "customer_id": "123-456-7890",
        })["platform"]
        self.assertEqual(state["status"], "connected")
        self.assertTrue(state["credentials_ok"])
        self.assertEqual(state["status_label"], "已连接 · 可干跑创建")
        payload = json.dumps(state, ensure_ascii=False)
        for secret in ("dev-token-secret", "refresh-secret", "oauth-secret"):
            self.assertNotIn(secret, payload)
        # local (no live) validation passes without touching the network
        local = platforms.test_platform(self.ctx, "google", live=False)
        self.assertTrue(local["ok"])
        self.assertFalse(local["live_called"])
        self.assertTrue(local["adapter_ready"])
        self.assertIn("可干跑", local["message"])
        # live probe: OAuth refresh token + searchStream (mocked transport)
        def fake_http(method, url, **kw):
            if "oauth2.googleapis.com" in url:
                return 200, {"access_token": "ga-token"}
            return 200, [{"results": [{"customer": {"id": "1234567890", "descriptiveName": "短剧户"}}]}]
        with mock.patch("overdrive.adapters._http_json", side_effect=fake_http) as fake:
            result = platforms.test_platform(self.ctx, "google", live=True)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["live_called"])
        self.assertTrue(result["adapter_ready"])
        self.assertIn("真实探测完成", result["message"])
        self.assertEqual(fake.call_count, 2)
        self.assertTrue(all(c["ok"] for c in result["checks"]))
        acct_check = next(c for c in result["checks"] if c["key"] == "accounts")
        self.assertIn("已添加 1 个账户", acct_check["detail"])
        self.assertEqual(self.audits[-1][0], "platform_test")

    def test_incomplete_checks_and_live_guard(self):
        res = platforms.test_platform(self.ctx, "tiktok")
        self.assertFalse(res["ok"])
        self.assertFalse(res["live_called"])
        self.assertIn("长期访问令牌 Access Token", [c["label"] for c in res["checks"] if not c["ok"]])
        self.assertIn("投放账户", [c["label"] for c in res["checks"] if not c["ok"]])
        # Meta token configured but account pool manually emptied -> cannot go live
        platforms.save_platform(self.ctx, "facebook", {"access_token": "EAAG-secret-token"})
        fb = self._item("facebook")
        self.assertEqual(fb["status"], "connected")
        acc_id = fb["accounts"][0]["id"]
        platforms.delete_account(self.ctx, "facebook", acc_id)
        fb2 = self._item("facebook")
        self.assertEqual(fb2["status"], "partial")
        self.assertEqual(fb2["status_label"], "待添加账户")
        res2 = platforms.test_platform(self.ctx, "facebook", live=True)
        self.assertFalse(res2["ok"])
        self.assertFalse(res2["live_called"])

    def test_facebook_accounts_sync_legacy_config(self):
        # legacy account is materialized when the first new account is added
        state = platforms.save_platform(self.ctx, "facebook", {
            "access_token": "EAAG-secret-token", "app_secret": "app-secret-value",
        })
        self.assertEqual(state["status"], "connected")
        self.assertTrue(state["live_ready"])
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["account_id"], "act_123456")
        self.assertEqual(cfg["access_token"], "")
        self.assertNotIn("app_secret", cfg)
        self.assertEqual(self.vault_data["access_token"], "EAAG-secret-token")
        self.assertEqual(self.vault_data["app_secret"], "app-secret-value")
        self.assertNotIn("EAAG-secret-token", json.dumps(state, ensure_ascii=False))

        added = platforms.add_account(self.ctx, "facebook", {
            "name": "北美01", "account_id": "987654321", "page_id": "555000", "default": True,
        })
        self.assertEqual(added["account"]["primary"], "act_987654321")
        self.assertEqual(added["platform"]["accounts_count"], 2)
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["account_id"], "act_987654321")
        self.assertEqual(cfg["page_id"], "555000")
        # switch default back to legacy account
        legacy_id = next(a["id"] for a in added["platform"]["accounts"] if a["primary"] == "act_123456")
        sw = platforms.default_account(self.ctx, "facebook", legacy_id)
        self.assertEqual(sw["platform"]["accounts_count"], 2)
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["account_id"], "act_123456")
        # deleting the last account clears legacy config defaults
        second_id = added["account"]["id"]
        platforms.delete_account(self.ctx, "facebook", second_id)
        platforms.delete_account(self.ctx, "facebook", legacy_id)
        cfg = json.loads(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["account_id"], "")
        self.assertEqual(cfg["page_id"], "")
        self.assertEqual(self._item("facebook")["status"], "partial")

    def test_reports_platform_dimension(self):
        store = LocalStore(self.base / "app.db")
        try:
            fb_rows = reports.generate_demo_insights(store, ["act_a"], days=2)
            tt_rows = reports.generate_demo_insights(store, ["tt_1"], days=2, seed="tt", platform="tiktok")
            self.assertGreater(fb_rows, 0)
            self.assertGreater(tt_rows, 0)
            opts = reports.filter_options(store)
            by_id = {p["value"]: p for p in opts["platforms"]}
            self.assertEqual(by_id["facebook"]["rows"], fb_rows)
            self.assertEqual(by_id["tiktok"]["rows"], tt_rows)
            self.assertEqual(by_id["google"]["rows"], 0)
            fb_sum = reports.summarize(store, group_by="account", platform="facebook")
            tt_sum = reports.summarize(store, group_by="account", platform="tiktok")
            self.assertEqual([r["key"] for r in fb_sum["rows"]], ["act_a"])
            self.assertEqual([r["key"] for r in tt_sum["rows"]], ["tt_1"])
            self.assertEqual(reports.summarize(store, platform="google")["row_count"], 0)
            all_sum = reports.summarize(store, group_by="account")
            self.assertEqual({r["key"] for r in all_sum["rows"]}, {"act_a", "tt_1"})
            self.assertTrue(any(c["platform"] == "tiktok" for c in opts["campaigns"]))
            store.upsert_insight({"account_id": "act_legacy", "date": "2026-12-01", "level": "campaign",
                                  "entity_id": "legacy_1", "spend": 1.0, "impressions": 10,
                                  "clicks": 1, "conversions": 0, "revenue": 0})
            legacy = [r for r in store.insights(account_id="act_legacy")]
            self.assertEqual(legacy[0]["platform"], "facebook")
            self.assertEqual(len(store.insights(platform="facebook", account_id="act_legacy")), 1)
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
