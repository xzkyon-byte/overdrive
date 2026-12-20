"""Tests for the P0/P1/P2 parity features (resources, cross preview,
IAM/RBAC, count quota, notify channels, creative labels, status translation).
All pure-local; no network, no live writes.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import adapters, creative, iam, resources, rules, safety
from overdrive.appstore import LocalStore


class BaseStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = LocalStore(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()


class ResourcePoolTests(BaseStore):
    def test_kinds_and_crud(self):
        self.assertIn("copy_pack", resources.KIND_LABELS)
        r = self.store.add_resource(kind="geo", name="东南亚", config={"countries": ["TH", "VN"]})
        self.assertEqual(r["kind"], "geo")
        self.assertEqual(len(self.store.list_resources(kind="geo")), 1)
        self.assertEqual(len(self.store.list_resources(kind="audience")), 0)
        self.store.update_resource(r["id"], name="SEA")
        self.assertEqual(self.store.get_resource(r["id"])["name"], "SEA")
        self.store.delete_resource(r["id"])
        self.assertEqual(self.store.list_resources(), [])

    def test_strategy_roundtrip(self):
        s = self.store.save_strategy("短剧拉新", {"budget": {"strategy": "campaign"}}, owner="alice")
        self.assertEqual(s["name"], "短剧拉新")
        self.assertEqual(self.store.list_strategies()[0]["config"]["budget"]["strategy"], "campaign")
        self.store.delete_strategy(s["id"])
        self.assertEqual(self.store.list_strategies(), [])

    def test_naming_placeholders(self):
        from datetime import datetime
        out = resources.expand_name("<剧名>_<日期>_<时分秒>_<动态标号>", index=7,
                                    now=datetime(2026, 12, 17, 20, 30, 5))
        self.assertTrue(out.endswith("_20261217_203005_7"))
        self.assertIn("<剧名>", out)  # unresolved token kept, no fabrication


class CrossPreviewTests(BaseStore):
    def test_cross_counts_and_split(self):
        geo = self.store.add_resource(kind="geo", name="G1", config={"countries": ["TH"]})
        aud = self.store.add_resource(kind="audience", name="A1", config={})
        pack = self.store.add_resource(kind="copy_pack", name="P1",
                                       config={"copies": [{"text": "a"}, {"text": "b"}]})
        spec = {"accounts": ["act_1"], "geos": [geo["id"]], "audiences": [aud["id"]],
                "copy_packs": [pack["id"]], "creatives": ["img1", "img2"],
                "max_adgroups": 10, "max_ads_per_adgroup": 2}
        r = resources.cross_preview(self.store, spec)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["counts"]["effective_ads"], 4)  # 1*1*1*2 creatives*2 copies
        self.assertEqual(r["counts"]["adgroups"], 2)
        self.assertEqual(r["counts"]["series"], 1)
        self.assertFalse(r["sample"][0]["name"] == "")
        self.assertEqual(r["auto_action"], "none")

    def test_missing_axis_is_unavailable_not_zero(self):
        r = resources.cross_preview(self.store, {"accounts": ["act_1"]})
        self.assertEqual(r["status"], "unavailable")
        self.assertIsNone(r["counts"]["effective_ads"])


class QuotaTests(BaseStore):
    def test_unconfigured_is_unavailable(self):
        r = safety.check_quota(self.store, requested=10, actor="alice")
        self.assertEqual(r["status"], "unavailable")
        self.assertIsNone(r["allowed"])

    def test_personal_and_enterprise_and_whitelist(self):
        self.store.save_quota("default", {"monthly_total": 100, "personal_default": 5,
                                          "whitelist": {"alice": 20}})
        r = safety.check_quota(self.store, requested=10, actor="alice", period="2026-12")
        self.assertTrue(r["allowed"])  # whitelist relaxes to 20
        r2 = safety.check_quota(self.store, requested=10, actor="bob", period="2026-12")
        self.assertFalse(r2["allowed"])  # default 5
        self.store.bump_quota_usage("alice", "2026-12", 15)
        r3 = safety.check_quota(self.store, requested=10, actor="alice", period="2026-12")
        self.assertFalse(r3["allowed"])  # 20-15=5 < 10

    def test_commit_records_usage(self):
        self.store.save_quota("default", {"monthly_total": 100, "personal_default": 10})
        out = safety.commit_quota(self.store, actor="alice", requested=6, period="2026-12")
        self.assertTrue(out["committed"])
        self.assertEqual(self.store.quota_usage("__all__", "2026-12"), 6)


class IAMTests(BaseStore):
    def test_bootstrap_login_roles(self):
        self.assertFalse(iam.bootstrap_status(self.store)["initialized"])
        admin = iam.create_user(self.store, username="Admin", password="secret1", role="admin")
        self.assertEqual(admin["username"], "admin")
        self.assertTrue(iam.bootstrap_status(self.store)["initialized"])
        self.assertIsNone(iam.authenticate(self.store, "admin", "wrong"))
        logged = iam.authenticate(self.store, "admin", "secret1")
        self.assertEqual(logged["role"], "admin")
        tok = iam.issue_session(self.store, logged)
        self.assertEqual(iam.user_for_token(self.store, tok)["id"], admin["id"])
        iam.revoke_session(self.store, tok)
        self.assertIsNone(iam.user_for_token(self.store, tok))

    def test_permissions(self):
        viewer = {"role": "viewer"}
        operator = {"role": "operator"}
        self.assertFalse(iam.can(viewer, "create.job"))
        self.assertTrue(iam.can(operator, "create.job"))
        self.assertTrue(iam.can(operator, "run.dry"))
        self.assertFalse(iam.can(operator, "manage.users"))
        self.assertTrue(iam.can({"role": "admin"}, "manage.users"))

    def test_duplicate_username_rejected(self):
        iam.create_user(self.store, username="u1", password="123456", role="viewer")
        with self.assertRaises(ValueError):
            iam.create_user(self.store, username="u1", password="123456", role="viewer")


class NotifyTests(BaseStore):
    def test_channels_and_cadence_validation(self):
        cfg = rules.validate_config({
            "action": {"type": "notify", "channels": ["console", "file"],
                       "cadence": "30m", "dnd": {"enabled": True, "start_hour": 22, "end_hour": 8}},
        })
        self.assertEqual(cfg["action"]["channels"], ["console", "file"])
        self.assertEqual(cfg["action"]["cadence"], "30m")
        with self.assertRaises(ValueError):
            rules.validate_config({"action": {"type": "notify", "channels": ["sms"]}})

    def test_notification_proposal_dnd_and_cadence(self):
        from datetime import datetime
        action = {"channels": ["console"], "cadence": "60m",
                  "dnd": {"enabled": True, "start_hour": 22, "end_hour": 8}}
        p = rules.notification_proposal(action, target_name="c1", metric="spend", metric_value=100,
                                        now=datetime(2026, 12, 17, 23, 0), last_sent=None)
        self.assertFalse(p["should_send"])  # DND
        p2 = rules.notification_proposal(action, target_name="c1", metric="spend", metric_value=100,
                                         now=datetime(2026, 12, 17, 10, 0),
                                         last_sent="2026-12-17 09:30:00")
        self.assertFalse(p2["should_send"])  # cadence


class CreativeLabelTests(unittest.TestCase):
    def test_label_mapping(self):
        result = {"groups": [{"members": [{"id": "1"}, {"id": "2"}, {"id": "3"}],
                              "similarity": 0.9, "risk": "high", "reasons": ["概念相同"]}],
                  "items": [{"id": "1"}, {"id": "2"}, {"id": "3"}]}
        out = creative.label_check(result)
        self.assertIn("1", out["labels"]["extremely_similar"]["ids"])
        self.assertIn("original", out["labels"])


class StatusTests(unittest.TestCase):
    def test_translate_known_and_unknown(self):
        r = adapters.translate_status("tiktok", "CAMPAIGN_STATUS_SKAN_REPORTING")
        self.assertTrue(r["translated"])
        self.assertIn("SKAN", r["label"])
        unknown = adapters.translate_status("tiktok", "SOMETHING_NEW")
        self.assertFalse(unknown["translated"])
        self.assertEqual(unknown["label"], "SOMETHING_NEW")


class ScalarFieldArrayRegression(unittest.TestCase):
    """地区选择器以数组提交 text 字段时，不得产生 str(list) 形式的污染值。"""

    def test_text_field_accepts_array_as_csv(self):
        out = adapters.clean_values("tiktok", {"location_ids": ["6252001", "1861060"]}, partial=True)
        self.assertEqual(out["location_ids"], "6252001,1861060")
        self.assertNotIn("[", out["location_ids"])

    def test_generic_region_text_field_array(self):
        out = adapters.clean_values("microsoft", {"target_locations": ["2840", "2826"]}, partial=True)
        self.assertEqual(out["target_locations"], "2840,2826")

    def test_multi_and_countries_still_are_lists(self):
        out = adapters.clean_values("google", {"countries": ["US", "GB"]}, partial=True)
        self.assertIsInstance(out["countries"], list)
        self.assertEqual(out["countries"], ["US", "GB"])

    def test_tiktok_plan_has_clean_location_ids(self):
        sc = adapters.schema("tiktok")
        vals = {}
        for sec in sc["sections"]:
            for f in sec["fields"]:
                k, t = f["key"], f["type"]
                if k == "location_ids":
                    vals[k] = ["6252001", "1861060"]
                elif "default" in f:
                    vals[k] = f["default"]
                elif t == "select" and f.get("options"):
                    vals[k] = f["options"][0]["value"]
                elif t in ("multi", "countries"):
                    vals[k] = []
                elif t == "number":
                    vals[k] = 1
                elif t == "switch":
                    vals[k] = False
                elif t == "url":
                    vals[k] = "https://example.com"
                else:
                    vals[k] = "测试"
        for k in ("campaign_name", "adgroup_name", "ad_name", "name"):
            if k in vals:
                vals[k] = "测试"
        cv = {}
        for f in sc.get("creatives", []):
            k = f["key"]
            if f["type"] == "url":
                cv[k] = "https://example.com"
            elif f["type"] == "select" and f.get("options"):
                cv[k] = f["options"][0]["value"]
            elif "default" not in f:
                cv[k] = "测试"
        vals["creatives"] = [cv]
        plan = adapters.build_steps("tiktok", vals, "1234567890")
        blob = json.dumps(plan, ensure_ascii=False)
        self.assertIn('"6252001"', blob)
        self.assertIn('"1861060"', blob)
        self.assertNotIn("['6252001'", blob)


class PostPermissionRegression(unittest.TestCase):
    """部署前审计：除登录/初始化外，所有写接口都必须做 RBAC 校验（匿名=只读访客）。"""

    def test_mutating_routes_deny_anonymous_and_viewer(self):
        from overdrive import iam, webui

        cases = [
            ("/api/rules", {}, "create.rule"),
            ("/api/rules/1/toggle", {"enabled": False}, "create.rule"),
            ("/api/rules/run", {"live": False}, "run.dry"),
            ("/api/rules/run", {"live": True}, "request.live"),
            ("/api/rules/rollback", {"run_id": 1, "live": True}, "request.live"),
            ("/api/config", {}, "manage.settings"),
            ("/api/jobs/start", {"live": False}, "create.job"),
            ("/api/jobs/start", {"live": True}, "request.live"),
            ("/api/jobs/clear", {}, "create.job"),
            ("/api/run", {"live": False}, "run.dry"),
            ("/api/run", {"live": True}, "request.live"),
            ("/api/preview", {}, "run.dry"),
            ("/api/resources", {}, "manage.resources"),
            ("/api/quotas", {}, "manage.quotas"),
            ("/api/iam/users", {}, "manage.users"),
            ("/api/platforms/facebook", {}, "manage.settings"),
            ("/api/platforms/facebook/accounts", {}, "manage.resources"),
            ("/api/platforms/tiktok/adapter/plan", {}, "run.dry"),
            ("/api/reports/sync", {"live": True}, "request.live"),
            ("/api/reports/demo", {}, "run.dry"),
            ("/api/safety/evaluate", {}, "run.dry"),
            ("/api/safety/config", {}, "manage.guardrails"),
            ("/api/assets/1/delete", {}, "create.job"),
            ("/api/unknown-mutation", {}, "manage.settings"),
        ]
        for path, body, perm in cases:
            self.assertEqual(webui._post_permission(path, body), perm, path)
            with self.assertRaises(PermissionError):
                iam.require(None, perm)
            with self.assertRaises(PermissionError):
                iam.require({"role": "viewer"}, perm)
        # operator: dry-run/规则可用；管理类设置被拒
        operator = {"role": "operator"}
        iam.require(operator, webui._post_permission("/api/jobs/start", {"live": False}))
        iam.require(operator, webui._post_permission("/api/rules", {}))
        with self.assertRaises(PermissionError):
            iam.require(operator, webui._post_permission("/api/config", {}))
        # 客户管理员：客户侧管理全部放行；实例级设置（manage.settings / manage.quotas）不属于客户
        admin = {"role": "admin", "scope": "customer"}
        for path, body, perm in cases:
            if perm in ("manage.settings", "manage.quotas"):
                with self.assertRaises(PermissionError):
                    iam.require(admin, perm)
            else:
                iam.require(admin, webui._post_permission(path, body))
        # 平台超级管理员（* 权限）全部放行
        owner = {"role": "super_admin", "scope": "platform"}
        for path, body, perm in cases:
            iam.require(owner, webui._post_permission(path, body))


if __name__ == "__main__":
    unittest.main()
