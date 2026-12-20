import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import platforms
from overdrive.client import GraphAPIError
from overdrive.config import load_settings


class FakeMetaClient:
    def __init__(self, account=None, page=None, account_exc=None, page_exc=None):
        self.account = account
        self.page = page
        self.account_exc = account_exc
        self.page_exc = page_exc
        self.calls = []

    def get_ad_account(self, account_id, **kw):
        self.calls.append(("get_ad_account", account_id))
        if self.account_exc:
            raise self.account_exc
        if self.account is not None:
            return self.account
        return {"id": account_id, "name": "北美短剧户", "account_status": 1, "currency": "USD"}

    def get_object(self, oid, **kw):
        self.calls.append(("get_object", oid))
        if self.page_exc:
            raise self.page_exc
        if self.page is not None:
            return self.page
        return {"id": oid, "name": "短剧官方主页"}


class AccountSelfCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.data_dir = self.base / "data"
        self.data_dir.mkdir()
        self.config_path = self.base / "config.json"
        self.config_path.write_text(json.dumps({"account_id": "", "page_id": "", "access_token": ""}), encoding="utf-8")
        self.vault_data = {}
        self.audits = []

        def get_settings():
            settings = load_settings(self.config_path)
            if self.vault_data.get("access_token"):
                settings.access_token = self.vault_data["access_token"]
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

    def _item(self, pid="facebook"):
        return next(p for p in platforms.list_platforms(self.ctx)["platforms"] if p["id"] == pid)

    def test_bad_format_fails_before_any_network(self):
        with mock.patch("overdrive.client.make_client") as mk:
            res = platforms.check_account(self.ctx, "facebook", {"name": "坏账户", "account_id": "234234", "page_id": ""})
        self.assertFalse(res["ok"])
        self.assertEqual(res["checks"][0]["key"], "format")
        self.assertFalse(res["checks"][0]["ok"])
        self.assertIn("8–20", res["checks"][0]["detail"])
        self.assertIn("字段格式不正确", res["message"])
        self.assertFalse(res["live_called"])
        mk.assert_not_called()
        # bad page format too
        res2 = platforms.check_account(self.ctx, "facebook", {"name": "坏主页", "account_id": "1234567890", "page_id": "abc"})
        self.assertFalse(res2["ok"])
        self.assertIn("主页", res2["checks"][0]["detail"])

    def test_missing_token_blocks_with_guidance(self):
        res = platforms.check_account(self.ctx, "facebook", {"name": "北美01", "account_id": "1234567890", "page_id": ""})
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("need_credentials"))
        self.assertFalse(res["live_called"])
        keys = {c["key"]: c for c in res["checks"]}
        self.assertTrue(keys["format"]["ok"])
        self.assertFalse(keys["meta_api"]["ok"])
        self.assertIn("访问令牌", keys["meta_api"]["detail"])
        self.assertIn("访问令牌", res["message"])
        # 未保存任何东西
        self.assertEqual(self._item()["accounts_count"], 0)

    def test_api_success_with_page_and_add(self):
        self.vault_data["access_token"] = "EAAG-valid-token"
        fake = FakeMetaClient()
        with mock.patch("overdrive.client.make_client", return_value=fake):
            res = platforms.check_account(self.ctx, "facebook", {
                "name": "北美01", "account_id": "1234567890", "page_id": "900112233",
            })
            self.assertTrue(res["ok"], res)
            self.assertTrue(res["live_called"])
            keys = {c["key"]: c for c in res["checks"]}
            self.assertTrue(keys["meta_api"]["ok"])
            self.assertTrue(keys["page"]["ok"])
            self.assertIn("北美短剧户", keys["meta_api"]["detail"])
            self.assertIn("短剧官方主页", keys["page"]["detail"])
            self.assertEqual(res["account"]["id"], "act_1234567890")
            self.assertEqual(fake.calls, [("get_ad_account", "act_1234567890"), ("get_object", "900112233")])

            added = platforms.add_account(self.ctx, "facebook", {
                "name": "北美01", "account_id": "1234567890", "page_id": "900112233", "default": True, "verify": True,
            })
        self.assertEqual(added["account"]["primary"], "act_1234567890")
        self.assertEqual(added["platform"]["accounts_count"], 1)
        self.assertEqual([a[0] for a in self.audits], ["platform_account_add"])

    def test_api_failure_blocks_add(self):
        self.vault_data["access_token"] = "EAAG-valid-token"
        exc = GraphAPIError("Unsupported get request. Object with ID 'act_2342342342' does not exist", code=100, subcode=33)
        fake = FakeMetaClient(account_exc=exc)
        with mock.patch("overdrive.client.make_client", return_value=fake):
            res = platforms.check_account(self.ctx, "facebook", {"name": "假账户", "account_id": "2342342342"})
            self.assertFalse(res["ok"])
            self.assertTrue(res["live_called"])
            self.assertIn("未通过 Meta API 核验", res["message"])
            with self.assertRaises(platforms.PlatformError) as err:
                platforms.add_account(self.ctx, "facebook", {
                    "name": "假账户", "account_id": "2342342342", "verify": True,
                })
        self.assertIn("自检未通过", str(err.exception))
        self.assertEqual(self._item()["accounts_count"], 0)
        self.assertNotIn("platform_account_add", [a[0] for a in self.audits])

    def test_disabled_account_and_invalid_token_blocked(self):
        self.vault_data["access_token"] = "EAAG-valid-token"
        disabled = FakeMetaClient(account={"id": "act_1234567890", "name": "停用户", "account_status": 2})
        with mock.patch("overdrive.client.make_client", return_value=disabled):
            res = platforms.check_account(self.ctx, "facebook", {"name": "停用", "account_id": "1234567890"})
        self.assertFalse(res["ok"])
        self.assertIn("已禁用", res["message"])
        expired = FakeMetaClient(account_exc=GraphAPIError("Error validating access token: Session has expired", code=190))
        with mock.patch("overdrive.client.make_client", return_value=expired):
            res2 = platforms.check_account(self.ctx, "facebook", {"name": "过期", "account_id": "1234567890"})
        self.assertFalse(res2["ok"])
        self.assertIn("无效或已过期", res2["message"])

    def test_nonexistent_page_blocks_but_page_permission_warns_only(self):
        self.vault_data["access_token"] = "EAAG-valid-token"
        missing = FakeMetaClient(page_exc=GraphAPIError("Object with ID '900112233' does not exist", code=100, subcode=33))
        with mock.patch("overdrive.client.make_client", return_value=missing):
            res = platforms.check_account(self.ctx, "facebook", {
                "name": "北美", "account_id": "1234567890", "page_id": "900112233"})
        self.assertFalse(res["ok"])
        self.assertIn("主页编号", res["message"])
        no_perm = FakeMetaClient(page_exc=GraphAPIError("(#10) Application does not have permission for this action", code=10, subcode=200))
        with mock.patch("overdrive.client.make_client", return_value=no_perm):
            res2 = platforms.check_account(self.ctx, "facebook", {
                "name": "北美", "account_id": "1234567890", "page_id": "900112233"})
        self.assertTrue(res2["ok"], res2)
        page_check = next(c for c in res2["checks"] if c["key"] == "page")
        self.assertTrue(page_check["skipped"])
        self.assertIn("未能核验主页", page_check["detail"])

    def test_non_meta_channels_live_self_check(self):
        # format error is caught before credentials
        bad = platforms.check_account(self.ctx, "tiktok", {"name": "TK", "advertiser_id": "abc"})
        self.assertFalse(bad["ok"])
        self.assertIn("格式", bad["checks"][0]["detail"])
        # valid format but channel token missing -> blocked with guidance, nothing saved
        res = platforms.check_account(self.ctx, "tiktok", {"name": "TK", "advertiser_id": "7000000000000000001"})
        self.assertFalse(res["ok"])
        self.assertTrue(res.get("need_credentials"))
        self.assertFalse(res["live_called"])
        with self.assertRaises(platforms.PlatformError) as err:
            platforms.add_account(self.ctx, "tiktok", {
                "name": "TK", "advertiser_id": "7000000000000000001", "verify": True})
        self.assertIn("凭据", str(err.exception))
        self.assertEqual(self._item("tiktok")["accounts_count"], 0)
        # configure channel token, mock TikTok advertiser lookup
        platforms.save_platform(self.ctx, "tiktok", {"access_token": "tt-token"})
        ok_payload = {"code": 0, "data": {"list": [{"advertiser_id": "7000000000000000001",
                                                      "advertiser_name": "北美短剧户", "status": "STATUS_ENABLE"}]}}
        with mock.patch("overdrive.adapters._http_json", return_value=(200, ok_payload)) as fake:
            res2 = platforms.check_account(self.ctx, "tiktok", {
                "name": "TK", "advertiser_id": "7000000000000000001"})
            self.assertTrue(res2["ok"], res2)
            self.assertTrue(res2["live_called"])
            self.assertIn("北美短剧户", res2["message"])
            added = platforms.add_account(self.ctx, "tiktok", {
                "name": "TK", "advertiser_id": "7000000000000000001", "verify": True})
        self.assertEqual(added["platform"]["accounts_count"], 1)
        self.assertEqual(fake.call_count, 2)
        # API rejects unknown advertiser -> add blocked
        with mock.patch("overdrive.adapters._http_json",
                        return_value=(200, {"code": 40002, "message": "Invalid advertiser_id"})):
            res3 = platforms.check_account(self.ctx, "tiktok", {
                "name": "坏号", "advertiser_id": "7000000000000000009"})
        self.assertFalse(res3["ok"])
        self.assertIn("40002", res3["message"])

    def test_update_rechecks_only_when_fields_change(self):
        self.vault_data["access_token"] = "EAAG-valid-token"
        with mock.patch("overdrive.client.make_client", return_value=FakeMetaClient()):
            added = platforms.add_account(self.ctx, "facebook", {
                "name": "旧名", "account_id": "1234567890", "verify": True})
        aid = added["account"]["id"]
        # 仅改名（账户字段未变）不联网重验，即使令牌被清空也能改名
        self.vault_data.pop("access_token", None)
        renamed = platforms.update_account(self.ctx, "facebook", aid, {
            "name": "新名", "account_id": "1234567890", "verify": True})
        self.assertEqual(renamed["account"]["name"], "新名")
        # 改账户 ID 且无令牌 -> 自检失败，不保存
        with self.assertRaises(platforms.PlatformError) as err:
            platforms.update_account(self.ctx, "facebook", aid, {
                "name": "新名", "account_id": "9876543210", "verify": True})
        self.assertIn("访问令牌", str(err.exception))
        self.assertEqual(self._item()["accounts"][0]["fields"]["account_id"], "act_1234567890")


if __name__ == "__main__":
    unittest.main()
