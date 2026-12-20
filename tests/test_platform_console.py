"""Platform console (multi-tenant) regression tests.

Covers: reversible password box, tenant CRUD / feature normalisation,
platform vs customer identity scopes, super-admin-only password reveal,
customer channel/strategy entitlement gate, and tenant data scoping helpers.
"""
from __future__ import annotations

import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from overdrive import appstore, iam, jobs as jobs_mod, secretbox, tenancy
from overdrive import webui as webui_mod
from overdrive.config import ConfigError


class SecretBoxTests(unittest.TestCase):
    def test_roundtrip_and_tamper(self):
        key = b"k" * 32
        token = secretbox.encrypt("Xinghe@2026", key)
        self.assertTrue(token.startswith(secretbox.PREFIX))
        self.assertNotIn("Xinghe", token)
        self.assertEqual(secretbox.decrypt(token, key), "Xinghe@2026")
        with self.assertRaises(ValueError):
            secretbox.decrypt(token, b"z" * 32)
        body = token[len(secretbox.PREFIX):].split(".")
        ct = bytearray(secretbox._b64d(body[1]))
        ct[0] ^= 1
        tampered = f"{secretbox.PREFIX}{body[0]}.{secretbox._b64e(bytes(ct))}.{body[2]}"
        with self.assertRaises(ValueError):
            secretbox.decrypt(tampered, key)
        self.assertEqual(secretbox.encrypt("", key), "")

    def test_key_file_generated_once(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / ".secret.key"
            k1 = secretbox.load_key(p)
            k2 = secretbox.load_key(p)
            self.assertEqual(k1, k2)
            self.assertGreaterEqual(len(k1), 16)


class TenancyTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = appstore.LocalStore(Path(self.td.name) / "test.db")

    def tearDown(self):
        self.store.close()
        self.td.cleanup()

    def test_normalize_features_filters_unknown_and_clamps_limits(self):
        feat = tenancy.normalize_features({
            "channels": ["facebook", "tiktok", "nope", "facebook"],
            "strategies": ["auto_rules", "bad_key", "auto_rules"],
            "limits": {"max_users": "-3", "max_accounts": "12"},
        })
        self.assertEqual(feat["channels"], ["facebook", "tiktok"])
        self.assertEqual(feat["strategies"], ["auto_rules"])
        self.assertEqual(feat["limits"], {"max_users": 0, "max_accounts": 12})
        self.assertEqual(tenancy.normalize_features(None), {"channels": [], "strategies": [], "limits": {"max_users": 0, "max_accounts": 0}})

    def test_catalog_and_plans(self):
        self.assertEqual(len(tenancy.CHANNELS), 8)
        self.assertIn("live_exec", tenancy.STRATEGY_KEYS)
        self.assertIn("super_admin", iam.PLATFORM_ROLES)
        ultimate = next(p for p in tenancy.PLANS if p["id"] == "ultimate")
        self.assertEqual(ultimate["channels"], list(tenancy.CHANNEL_IDS))
        self.assertEqual(ultimate["strategies"], list(tenancy.STRATEGY_KEYS))
        meta = next(p for p in tenancy.PLANS if p["id"] == "meta")
        self.assertEqual(meta["channels"], ["facebook"])

    def test_tenant_crud_and_limits(self):
        t = tenancy.create_tenant(self.store, name="星河短剧", plan="meta",
                                  features={"channels": ["facebook"], "strategies": ["report_export"]})
        self.assertEqual(t["status"], "active")
        self.assertEqual(t["features"]["channels"], ["facebook"])
        self.assertTrue(tenancy.tenant_usable(t))
        self.assertIn("Meta", tenancy.features_summary(t["features"])["channel_labels"])

        updated = tenancy.update_tenant(self.store, t["id"], name="星河短剧2", status="suspended",
                                        features={"channels": ["facebook", "tiktok"]})
        self.assertEqual(updated["name"], "星河短剧2")
        self.assertFalse(tenancy.tenant_usable(updated))
        self.assertEqual(tenancy.allowed_features(updated)["channels"], set())
        back = tenancy.update_tenant(self.store, t["id"], status="active")
        self.assertEqual(tenancy.allowed_features(back)["channels"], {"facebook", "tiktok"})

        # expired tenant is not usable even when active
        expired = tenancy.update_tenant(self.store, t["id"], expires_at="2020-01-01")
        self.assertTrue(expired["expired"])
        self.assertFalse(tenancy.tenant_usable(expired))

        iam.create_user(self.store, username="cust1", password="secret1", role="admin",
                        tenant_id=t["id"], scope="customer")
        with self.assertRaises(ValueError):
            tenancy.delete_tenant(self.store, t["id"])
        iam.delete_user(self.store, iam.list_users(self.store, tenant_id=t["id"])[0]["id"])
        tenancy.delete_tenant(self.store, t["id"])
        self.assertIsNone(tenancy.get_tenant(self.store, t["id"]))

    def test_platform_default_settings_normalize_and_persist(self):
        # built-in defaults for new customers
        self.assertEqual(tenancy.get_platform_settings(self.store), tenancy.DEFAULT_PLATFORM_SETTINGS)
        self.assertEqual(tenancy.normalize_platform_settings({})["plan"], "meta")
        self.assertEqual(tenancy.normalize_platform_settings({"channels": []})["channels"], [])
        # invalid plan falls back; unknown channels/strategies filtered; limits clamped; days clamped
        norm = tenancy.normalize_platform_settings({
            "plan": "bogus", "channels": ["tiktok", "nope"], "strategies": ["auto_rules", "bad"],
            "limits": {"max_users": -5, "max_accounts": 999999}, "expires_days": 9999,
        })
        self.assertEqual(norm["plan"], "meta")
        self.assertEqual(norm["channels"], ["tiktok"])
        self.assertEqual(norm["strategies"], ["auto_rules"])
        self.assertEqual(norm["limits"], {"max_users": 0, "max_accounts": 100000})
        self.assertEqual(norm["expires_days"], 3650)
        saved = tenancy.save_platform_settings(self.store, {
            "plan": "growth", "channels": ["facebook", "tiktok"],
            "strategies": ["resource_pools", "report_export"],
            "limits": {"max_users": 5, "max_accounts": 3}, "expires_days": 30,
        })
        self.assertEqual(saved["plan"], "growth")
        self.assertEqual(tenancy.get_platform_settings(self.store)["limits"], {"max_users": 5, "max_accounts": 3})
        self.assertTrue(any(a["action"] == "platform_settings_save" for a in self.store.list_audit(20)))
        reset = tenancy.reset_platform_settings(self.store)
        self.assertEqual(reset, tenancy.DEFAULT_PLATFORM_SETTINGS)
        self.assertTrue(any(a["action"] == "platform_settings_reset" for a in self.store.list_audit(20)))


class IamTenantTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = appstore.LocalStore(Path(self.td.name) / "test.db")
        self.tenant = tenancy.create_tenant(self.store, name="客户A",
                                            features={"channels": ["facebook"]})

    def tearDown(self):
        self.store.close()
        self.td.cleanup()

    def test_role_permission_separation(self):
        superu = {"role": "super_admin", "scope": "platform", "tenant_id": 0}
        op = {"role": "platform_op", "scope": "platform", "tenant_id": 0}
        cust_admin = {"role": "admin", "scope": "customer", "tenant_id": self.tenant["id"]}
        cust_op = {"role": "operator", "scope": "customer", "tenant_id": self.tenant["id"]}

        self.assertTrue(iam.can(superu, "reveal.password"))
        self.assertTrue(iam.can(superu, "manage.platform.staff"))
        self.assertTrue(iam.can(op, "manage.tenants"))
        self.assertTrue(iam.can(op, "reset.password"))
        self.assertFalse(iam.can(op, "reveal.password"))
        self.assertFalse(iam.can(op, "manage.platform.staff"))
        self.assertTrue(iam.can(op, "change.own.password"))
        self.assertFalse(iam.can(op, "manage.platform.settings"))
        self.assertFalse(iam.can(op, "manage.settings"))
        # customer admin is NOT an instance admin: no settings / quota / password reveal
        self.assertFalse(iam.can(cust_admin, "manage.settings"))
        self.assertFalse(iam.can(cust_admin, "manage.quotas"))
        self.assertFalse(iam.can(cust_admin, "reveal.password"))
        self.assertTrue(iam.can(cust_admin, "manage.users"))
        self.assertTrue(iam.can(cust_admin, "manage.guardrails"))
        self.assertTrue(iam.can(cust_admin, "create.job"))
        self.assertFalse(iam.can(cust_op, "manage.users"))
        self.assertTrue(iam.can(cust_op, "run.dry"))
        self.assertFalse(iam.can(None, "create.job"))

    def test_password_encrypted_copy_reveal_and_reset(self):
        u = iam.create_user(self.store, username="cust_boss", password="Init@2026",
                            role="admin", tenant_id=self.tenant["id"], scope="customer")
        self.assertTrue(u["has_password"])
        row = self.store._q("SELECT pass_hash, password_enc FROM users WHERE id = ?", (u["id"],))[0]
        self.assertNotIn("Init@2026", row["password_enc"])
        self.assertEqual(iam.reveal_password(self.store, u["id"]), "Init@2026")

        # reset_password never invents a random secret: operator must supply the new password
        with self.assertRaises(ValueError):
            iam.reset_password(self.store, u["id"])
        user2, new_pwd = iam.reset_password(self.store, u["id"], "ManualPwd@2026")
        self.assertEqual(new_pwd, "ManualPwd@2026")
        self.assertIsNone(iam.authenticate(self.store, "cust_boss", "Init@2026"))
        self.assertIsNotNone(iam.authenticate(self.store, "cust_boss", new_pwd))
        self.assertEqual(iam.reveal_password(self.store, u["id"]), new_pwd)

    def test_legacy_hash_only_user_backfills_display_copy_on_login(self):
        salt, digest = iam._hash("Legacy@2026", iterations=iam.LEGACY_PBKDF2_ITERATIONS)
        uid = self.store._exec(
            "INSERT INTO users (username, display_name, pass_hash, role, active, created_at, updated_at, "
            "tenant_id, scope, password_enc) VALUES (?,?,?,?,1,?,?,?,?,'')",
            ("legacy_u", "Legacy", f"{salt}${digest}", "viewer", appstore.now_str(),
             appstore.now_str(), self.tenant["id"], "customer"),
        )
        with self.assertRaises(ValueError):
            iam.reveal_password(self.store, uid)
        self.assertIsNotNone(iam.authenticate(self.store, "legacy_u", "Legacy@2026"))
        self.assertEqual(iam.reveal_password(self.store, uid), "Legacy@2026")
        # legacy cost/format is transparently upgraded to the current PBKDF2 cost on login
        upgraded = self.store._q("SELECT pass_hash FROM users WHERE id = ?", (uid,))[0]["pass_hash"]
        self.assertTrue(upgraded.startswith(f"pbkdf2${iam.PBKDF2_ITERATIONS}$"), upgraded[:30])

    def test_user_uniqueness_and_tenant_scoping(self):
        iam.create_user(self.store, username="a1", password="secret1", role="viewer",
                        tenant_id=self.tenant["id"], scope="customer")
        with self.assertRaises(ValueError):
            iam.create_user(self.store, username="a1", password="secret1", role="viewer",
                            tenant_id=self.tenant["id"], scope="customer")
        iam.create_user(self.store, username="plat", password="secret1", role="platform_op",
                        scope="platform")
        self.assertEqual(len(iam.list_users(self.store, tenant_id=self.tenant["id"])), 1)
        self.assertEqual(len(iam.list_users(self.store, scope="platform")), 1)
        self.assertEqual(len(iam.list_users(self.store)), 2)

    def test_legacy_admin_migrates_to_platform_owner(self):
        self.store.close()
        self.td.cleanup()
        self.td = tempfile.TemporaryDirectory()
        self.store = appstore.LocalStore(Path(self.td.name) / "legacy.db")
        salt, digest = iam._hash("LegacyTest#2025", iterations=iam.LEGACY_PBKDF2_ITERATIONS)
        self.store._exec(
            "INSERT INTO users (username, display_name, pass_hash, role, active, created_at, updated_at) "
            "VALUES ('admin','老管理员',?,'admin',1,?,?)",
            (f"{salt}${digest}", appstore.now_str(), appstore.now_str()),
        )
        self.assertTrue(iam.migrate_legacy_admin(self.store))
        row = self.store._q("SELECT role, scope, tenant_id FROM users WHERE username = 'admin'")[0]
        self.assertEqual((row["role"], row["scope"], row["tenant_id"]), ("super_admin", "platform", 0))
        self.assertFalse(iam.migrate_legacy_admin(self.store))


class WebuiEntitlementTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = appstore.LocalStore(Path(self.td.name) / "test.db")
        self._orig_store = None
        from overdrive import webui
        self.webui = webui
        self._orig_store = webui.STORE
        webui.STORE = self.store

    def tearDown(self):
        self.webui.STORE = self._orig_store
        self.store.close()
        self.td.cleanup()

    def _tenant_user(self, features, username="cu", role="admin"):
        t = tenancy.create_tenant(self.store, name="租户-" + username, features=features)
        u = iam.create_user(self.store, username=username, password="secret1", role=role,
                            tenant_id=t["id"], scope="customer")
        return t, u

    def test_post_permission_mapping_for_platform_console(self):
        pm = self.webui._post_permission
        self.assertEqual(pm("/api/platform/tenants", {}), "manage.tenants")
        self.assertEqual(pm("/api/platform/users", {"action": "create"}), "manage.tenants")
        self.assertEqual(pm("/api/platform/users", {"action": "reveal_password"}), "reveal.password")
        self.assertEqual(pm("/api/platform/users", {"action": "reset_password"}), "reset.password")
        self.assertEqual(pm("/api/platform/staff", {}), "manage.platform.staff")
        self.assertEqual(pm("/api/platform/accounts/assign", {}), "manage.tenants")
        self.assertEqual(pm("/api/platform/settings", {"action": "save"}), "manage.platform.settings")
        self.assertEqual(pm("/api/platform/password", {}), "change.own.password")
        self.assertEqual(pm("/api/platform/overview", {}), "view.platform.data")
        self.assertEqual(pm("/api/quotas", {}), "manage.quotas")
        self.assertEqual(pm("/api/platforms/facebook/test", {}), "manage.settings")
        self.assertEqual(pm("/api/safety/config", {}), "manage.guardrails")

    def test_tenant_key_and_cbo_detection(self):
        _, u = self._tenant_user({"channels": ["facebook"]})
        self.assertEqual(self.webui._tenant_key(u, "default"), f"t{u['tenant_id']}:default")
        platform_user = {"role": "super_admin", "scope": "platform", "tenant_id": 0}
        self.assertEqual(self.webui._tenant_key(platform_user, "default"), "default")
        self.assertEqual(self.webui._tenant_key(None, "default"), "t0:default")
        self.assertTrue(self.webui._uses_cbo({"form": {"budget": {"strategy": "campaign"}}}))
        self.assertFalse(self.webui._uses_cbo({"form": {"budget": {"strategy": "adset"}}}))
        self.assertTrue(self.webui._uses_cbo({"config": {"scope": {"cbo": True}}}))
        self.assertTrue(self.webui._uses_cbo({"document": {"tasks": [{"budget": {"strategy": "campaign"}}]}}))

    def test_customer_channel_and_strategy_gate(self):
        _, u = self._tenant_user({"channels": ["facebook"], "strategies": ["report_export"]})
        enf = self.webui._enforce_entitlement
        enf(u, "/api/platforms/facebook")
        enf(u, "/api/platforms/facebook/adapter/plan")
        enf(u, "/api/meta")
        enf(u, "/api/reports/export")
        for path in ("/api/platforms/tiktok", "/api/rules", "/api/resources", "/api/strategies",
                     "/api/resources/cross-preview", "/api/safety/config", "/api/signals/fatigue",
                     "/api/growth/plan"):
            with self.assertRaises(PermissionError, msg=path):
                enf(u, path)
        # live execution requires live_exec
        with self.assertRaises(PermissionError):
            enf(u, "/api/run", body={"live": True, "document": {"tasks": []}})
        with self.assertRaises(PermissionError):
            enf(u, "/api/jobs/start", body={"live": True})
        # platform team bypasses tenant entitlements
        plat = {"role": "super_admin", "scope": "platform", "tenant_id": 0, "id": 99}
        for path in ("/api/platforms/tiktok", "/api/rules", "/api/run"):
            enf(plat, path, body={"live": True})

    def test_customer_strategies_and_cbo_gate(self):
        _, u = self._tenant_user({"channels": ["facebook"], "strategies": ["auto_rules"]}, username="cu2")
        enf = self.webui._enforce_entitlement
        enf(u, "/api/rules")
        with self.assertRaises(PermissionError):
            enf(u, "/api/rules", body={"config": {"scope": {"cbo": True}}})
        enf(u, "/api/rules", body={"config": {"scope": {"cbo": False}}})
        with self.assertRaises(PermissionError):
            enf(u, "/api/form-to-task", body={"form": {"budget": {"strategy": "campaign"}}})
        enf(u, "/api/form-to-task", body={"form": {"budget": {"strategy": "adset"}}})

    def test_suspended_or_unassigned_customer_is_blocked(self):
        t, u = self._tenant_user({"channels": ["facebook"]})
        tenancy.update_tenant(self.store, t["id"], status="suspended")
        with self.assertRaises(PermissionError):
            self.webui._enforce_entitlement(u, "/api/platforms/facebook")
        orphan = {"role": "admin", "scope": "customer", "tenant_id": 0}
        with self.assertRaises(PermissionError):
            self.webui._enforce_entitlement(orphan, "/api/reports/summary")

    def test_scope_helpers_and_platform_payload_filtering(self):
        t, u = self._tenant_user({"channels": ["facebook"]})
        plat = {"role": "super_admin", "scope": "platform", "tenant_id": 0}
        self.assertIsNone(self.webui._scope_tid(plat))
        self.assertEqual(self.webui._scope_tid(u), t["id"])
        self.assertEqual(self.webui._scope_tid(None), 0)  # anonymous guest = demo scope 0
        self.assertEqual(self.webui._scope_tid({"scope": "customer", "tenant_id": 0}), -1)
        self.assertTrue(self.webui._tenant_row_visible(u, {"tenant_id": t["id"]}))
        self.assertFalse(self.webui._tenant_row_visible(u, {"tenant_id": t["id"] + 1}))
        self.assertTrue(self.webui._tenant_row_visible(plat, {"tenant_id": 999}))

        fake = {
            "platforms": [
                {"id": "facebook", "accounts": [
                    {"id": "a", "tenant_id": t["id"], "default": True},
                    {"id": "b", "tenant_id": 0, "default": False},
                ], "accounts_count": 2, "status": "connected", "adapter_ready": True},
                {"id": "tiktok", "accounts": [], "accounts_count": 0, "status": "unconfigured",
                 "adapter_ready": True},
            ],
            "summary": {},
        }
        scoped = self.webui._scope_platforms_payload(fake, u)
        self.assertEqual([p["id"] for p in scoped["platforms"]], ["facebook"])
        self.assertEqual([a["id"] for a in scoped["platforms"][0]["accounts"]], ["a"])
        self.assertEqual(scoped["summary"]["accounts_total"], 1)
        full = self.webui._scope_platforms_payload(fake, plat)
        self.assertEqual(len(full["platforms"]), 2)

    # ---- 子用户（同客户用户组）可见范围：租户内再收敛到渠道 / 策略子集 ----
    def test_sub_user_feature_scope_narrows_tenant_grants(self):
        t = tenancy.create_tenant(self.store, name="客户-范围",
                                  features={"channels": ["facebook", "tiktok"],
                                            "strategies": ["auto_rules", "report_export"]})
        admin = iam.create_user(self.store, username="scope_admin", password="secret1", role="admin",
                                tenant_id=t["id"], scope="customer")
        sub = iam.create_user(self.store, username="scope_sub", password="secret1", role="operator",
                              tenant_id=t["id"], scope="customer",
                              feature_scope={"channels": ["facebook"], "strategies": ["report_export"]})
        self.assertTrue(sub["restricted"])
        self.assertEqual(sub["feature_scope"], {"channels": ["facebook"], "strategies": ["report_export"]})
        # admin role always inherits the tenant's full grants; scope is discarded
        admin_scoped = iam.update_user(self.store, admin["id"], feature_scope={"channels": ["facebook"]})
        self.assertFalse(admin_scoped["restricted"])
        self.assertIsNone(admin_scoped["feature_scope"])

        # tenant-level = both channels/strategies; admin unchanged, sub narrowed
        self.assertEqual(self.webui._allowed_sets(admin),
                         ({"facebook", "tiktok"}, {"auto_rules", "report_export"}))
        self.assertEqual(self.webui._allowed_sets(sub), ({"facebook"}, {"report_export"}))
        # narrowing can never exceed the tenant: google / guardrails are not enabled here
        narrowed = dict(sub)
        narrowed["feature_scope"] = {"channels": ["google"], "strategies": ["guardrails"]}
        self.assertEqual(self.webui._allowed_sets(narrowed), (set(), set()))
        # updating the tenant later still applies to non-scoped keys (strategies follows tenant)
        empty_key = dict(sub)
        empty_key["feature_scope"] = {"channels": []}
        tenancy.update_tenant(self.store, t["id"], features={
            "channels": ["facebook", "tiktok"], "strategies": ["auto_rules", "report_export", "guardrails"]})
        self.assertEqual(self.webui._allowed_sets(empty_key),
                         (set(), {"auto_rules", "report_export", "guardrails"}))

        enf = self.webui._enforce_entitlement
        enf(sub, "/api/platforms/facebook")
        enf(sub, "/api/reports/export")
        with self.assertRaises(PermissionError) as cm:
            enf(sub, "/api/platforms/tiktok")
        self.assertIn("子用户未被分配渠道", str(cm.exception))
        with self.assertRaises(PermissionError) as cm2:
            enf(sub, "/api/rules")
        self.assertIn("子用户未被分配高级策略", str(cm2.exception))
        # 平台方仍按租户口径，不因子用户字段受影响
        enf(admin, "/api/platforms/tiktok")
        enf(admin, "/api/rules")

    def test_parse_user_scope_bounds_and_inherit(self):
        t = tenancy.create_tenant(self.store, name="客户-校验",
                                  features={"channels": ["facebook", "tiktok"],
                                            "strategies": ["report_export", "auto_rules"]})
        parse = self.webui._parse_user_scope
        self.assertTrue(self.webui._scope_in_body({"channels": []}))
        self.assertFalse(self.webui._scope_in_body({"action": "update", "id": 1, "active": True}))
        # all tenant features selected => inherit (None, follows future grants)
        self.assertIsNone(parse({"channels": ["facebook", "tiktok"],
                                 "strategies": ["report_export", "auto_rules"]}, t))
        self.assertEqual(parse({"channels": ["facebook"], "strategies": []}, t),
                         {"channels": ["facebook"], "strategies": []})
        self.assertEqual(parse({"feature_scope": {"strategies": ["report_export"]}}, t),
                         {"strategies": ["report_export"]})
        with self.assertRaises(ConfigError) as cm:
            parse({"channels": ["google"], "strategies": []}, t)
        self.assertIn("未开通渠道", str(cm.exception))
        with self.assertRaises(ConfigError) as cm2:
            parse({"channels": ["facebook"], "strategies": ["guardrails"]}, t)
        self.assertIn("未开通策略", str(cm2.exception))

    def test_sub_user_accounts_jobs_and_tasks_are_channel_filtered(self):
        t = tenancy.create_tenant(self.store, name="客户-数据",
                                  features={"channels": ["facebook", "tiktok"],
                                            "strategies": ["report_export"]})
        t2 = tenancy.create_tenant(self.store, name="客户-B", features={"channels": ["facebook"]})
        admin = iam.create_user(self.store, username="data_admin", password="secret1", role="admin",
                                tenant_id=t["id"], scope="customer")
        sub = iam.create_user(self.store, username="data_sub", password="secret1", role="operator",
                              tenant_id=t["id"], scope="customer",
                              feature_scope={"channels": ["facebook"]})
        other = iam.create_user(self.store, username="data_other", password="secret1", role="admin",
                                tenant_id=t2["id"], scope="customer")
        accounts = [
            {"platform": "facebook", "record_id": "r1", "primary": "act_fb_a", "tenant_id": t["id"], "name": "A"},
            {"platform": "tiktok", "record_id": "r2", "primary": "act_tt_a", "tenant_id": t["id"], "name": "A"},
            {"platform": "facebook", "record_id": "r3", "primary": "act_fb_b", "tenant_id": t2["id"], "name": "B"},
            {"platform": "facebook", "record_id": "r4", "primary": "act_demo", "tenant_id": 0, "name": "demo"},
        ]
        with mock.patch.object(self.webui, "_platform_accounts_raw", return_value=accounts):
            # 同客户同组：admin 看本客户全部渠道；子用户只看被分配的 Meta 账户；其他客户完全隔离
            self.assertEqual(self.webui._scoped_account_ids(admin), {"act_fb_a", "act_tt_a"})
            self.assertEqual(self.webui._scoped_account_ids(sub), {"act_fb_a"})
            self.assertEqual(self.webui._scoped_account_ids(other), {"act_fb_b"})
            self.assertTrue(self.webui._account_visible(sub, "act_fb_a"))
            self.assertFalse(self.webui._account_visible(sub, "act_tt_a"))
            self.assertFalse(self.webui._account_visible(admin, "act_fb_b"))
            self.assertFalse(self.webui._account_visible(other, "act_fb_a"))
            # 子用户不能把任务投到未分配的 TikTok 账户
            with self.assertRaises(PermissionError):
                self.webui._validate_document_scope(sub, {"tasks": [
                    {"platform": "tiktok", "account_id": "act_tt_a"}]})
            with self.assertRaises(PermissionError):
                self.webui._validate_document_scope(sub, {"tasks": [
                    {"platform": "facebook", "account_id": "act_fb_b"}]})
            # 本客户 + 已分配渠道的账户可以正常提交
            self.webui._validate_document_scope(sub, {"tasks": [
                {"platform": "facebook", "account_id": "act_fb_a"}]})

        # 任务文档按子用户渠道过滤；隐藏渠道任务在保存合并时保留
        doc = {"tasks": [{"platform": "facebook", "name": "fb"},
                         {"platform": "tiktok", "name": "tt"}]}
        visible = self.webui._tasks_visible_to(sub, doc)
        self.assertEqual([x["name"] for x in visible["tasks"]], ["fb"])
        self.assertEqual(len(self.webui._tasks_visible_to(admin, doc)["tasks"]), 2)

        # 子用户不能看到包含未分配渠道的 job（简报/台账/详情同一判定）
        mk = lambda **kw: {"id": kw.get("id", 1), "tenant_id": kw.get("tid", t["id"]),
                           "platforms": kw.get("plats", []), "ledger": kw.get("ledger", "")}
        self.assertTrue(self.webui._job_visible(sub, mk(plats=["facebook"])))
        self.assertFalse(self.webui._job_visible(sub, mk(plats=["tiktok"])))
        self.assertFalse(self.webui._job_visible(sub, mk(plats=["facebook", "tiktok"])))
        self.assertFalse(self.webui._job_visible(sub, mk(plats=["facebook"], tid=t2["id"])))
        self.assertTrue(self.webui._job_visible(admin, mk(plats=["tiktok"])))
        self.assertFalse(self.webui._job_visible(other, mk(plats=["facebook"])))

        fake_jobs = [mk(id=1, plats=["facebook"], ledger="runs/a.jsonl"),
                     mk(id=2, plats=["tiktok"], ledger="runs/b.jsonl"),
                     mk(id=3, plats=["facebook"], tid=t2["id"], ledger="runs/c.jsonl")]
        stub = type("Stub", (), {"list": staticmethod(lambda brief=True: fake_jobs)})()
        with mock.patch.object(self.webui, "JOBS", stub):
            self.assertEqual([j["id"] for j in self.webui._scoped_jobs(sub)],
                             [1])
            self.assertEqual(self.webui._scoped_ledger_names(sub), {"a.jsonl"})
            self.assertEqual(self.webui._scoped_ledger_names(admin), {"a.jsonl", "b.jsonl"})
            self.assertEqual(self.webui._scoped_ledger_names(other), {"c.jsonl"})

    def test_job_brief_includes_tenant_and_platforms(self):
        jm = jobs_mod.JobManager()
        jm._jobs.append({"id": 7, "name": "job", "status": "success", "tenant_id": 3,
                         "platforms": ["facebook"]})
        brief = jm.list(brief=True)[0]
        self.assertEqual(brief["tenant_id"], 3)
        self.assertEqual(brief["platforms"], ["facebook"])

    def test_platform_accounts_are_management_only(self):
        mgmt = self.webui._platform_mgmt_endpoint
        for path in ("/api/platform/overview", "/api/platform/tenants", "/api/platform/users",
                     "/api/platform/staff", "/api/platform/accounts/assign", "/api/platform/catalog",
                     "/api/platform/settings", "/api/platform/password",
                     "/api/iam/me", "/api/iam/users", "/api/iam/roles", "/api/iam/login",
                     "/api/iam/logout", "/api/doctor", "/api/audit"):
            self.assertTrue(mgmt(path), path)
        for path in ("/api/reports/summary", "/api/reports/trend", "/api/meta",
                     "/api/tasks", "/api/jobs", "/api/jobs/start", "/api/rules", "/api/resources",
                     "/api/strategies", "/api/assets", "/api/assets/upload", "/api/templates",
                     "/api/safety/config", "/api/signals/fatigue", "/api/creative/check",
                     "/api/growth/plan", "/api/run", "/api/preview", "/api/form-to-task",
                     "/api/runs", "/api/quotas", "/api/targets", "/api/me",
                     "/api/status/translate", "/api/ads-archive/search", "/api/config",
                     "/api/platforms", "/api/platforms/facebook", "/api/platforms/facebook/test",
                     "/api/platforms/facebook/accounts", "/api/platforms/facebook/accounts/act_1",
                     "/api/platforms/facebook/adapter", "/api/platforms/facebook/adapter/plan"):
            self.assertFalse(mgmt(path), path)
        plat = {"role": "super_admin", "scope": "platform", "tenant_id": 0, "id": 99}
        op = {"role": "platform_op", "scope": "platform", "tenant_id": 0, "id": 98}
        self.webui._block_platform_ad_ops(plat, "/api/platform/overview")
        self.webui._block_platform_ad_ops(op, "/api/platform/users")
        for path in ("/api/reports/summary", "/api/run", "/api/jobs/start", "/api/rules",
                     "/api/assets/upload"):
            with self.assertRaises(PermissionError) as cm:
                self.webui._block_platform_ad_ops(plat, path)
            self.assertIn("客户账号登录", str(cm.exception))
            with self.assertRaises(PermissionError):
                self.webui._block_platform_ad_ops(op, path)
        # customer accounts and anonymous guests are governed by tenant/role rules instead
        cust = {"role": "admin", "scope": "customer", "tenant_id": 1}
        self.webui._block_platform_ad_ops(cust, "/api/reports/summary")
        self.webui._block_platform_ad_ops(None, "/api/reports/summary")


class _FakeHandler(webui_mod.ConsoleHandler):
    """Minimal handler double for calling ConsoleHandler._api_get/_api_post in-process."""

    def __init__(self, token=None):
        self.headers = {"X-Session": token} if token else {}
        self.path = "/"
        self.rfile = io.BytesIO(b"")
        self.wfile = io.BytesIO()
        self.status = None

    def send_response(self, code, message=None):
        self.status = code

    def send_header(self, k, v):
        pass

    def end_headers(self):
        pass

    def log_message(self, *a):
        pass

    def json(self):
        return json.loads(self.wfile.getvalue().decode("utf-8"))


class CustomerSubUserApiTests(unittest.TestCase):
    """End-to-end (in-process) RBAC for customer admins managing sub-users."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = appstore.LocalStore(Path(self.td.name) / "test.db")
        from overdrive import webui
        self.webui = webui
        self._orig_store = webui.STORE
        webui.STORE = self.store
        self.ta = tenancy.create_tenant(self.store, name="客户A",
                                        features={"channels": ["facebook", "tiktok"],
                                                  "strategies": ["report_export"]})
        self.tb = tenancy.create_tenant(self.store, name="客户B",
                                        features={"channels": ["facebook"]})
        self.admin_a = iam.create_user(self.store, username="admin_a", password="secret1", role="admin",
                                       tenant_id=self.ta["id"], scope="customer")
        self.admin_b = iam.create_user(self.store, username="admin_b", password="secret1", role="admin",
                                       tenant_id=self.tb["id"], scope="customer")
        self.platform = iam.create_user(self.store, username="owner", password="secret1",
                                        role="super_admin", scope="platform")
        self.tok_a = iam.issue_session(self.store, self.admin_a)
        self.tok_b = iam.issue_session(self.store, self.admin_b)
        self.tok_p = iam.issue_session(self.store, self.platform)

    def tearDown(self):
        self.webui.STORE = self._orig_store
        self.store.close()
        self.td.cleanup()

    def _get(self, token, path="/api/iam/users", query=None):
        h = _FakeHandler(token)
        self.webui.ConsoleHandler._api_get(h, path, query or {})
        return h.json()

    def _post(self, token, body, path="/api/iam/users"):
        h = _FakeHandler(token)
        self.webui.ConsoleHandler._api_post(h, path, body)
        return h.json()

    def test_tenant_admin_creates_and_scopes_sub_users_only(self):
        res = self._post(self.tok_a, {"action": "create", "username": "sub_a", "password": "secret1",
                                      "role": "operator", "channels": ["facebook"], "strategies": []})
        sub = res["user"]
        self.assertEqual(sub["tenant_id"], self.ta["id"])
        self.assertEqual(sub["scope"], "customer")
        self.assertEqual(sub["feature_scope"], {"channels": ["facebook"], "strategies": []})
        # all-tenant selection collapses to "inherit"
        res2 = self._post(self.tok_a, {"action": "create", "username": "sub_a2", "password": "secret1",
                                       "role": "viewer", "channels": ["facebook", "tiktok"],
                                       "strategies": ["report_export"]})
        self.assertIsNone(res2["user"]["feature_scope"])
        # customers can never mint tenant admins
        with self.assertRaises(ConfigError):
            self._post(self.tok_a, {"action": "create", "username": "sub_bad", "password": "secret1",
                                    "role": "admin", "channels": ["facebook"], "strategies": []})
        # cannot grant channels/strategies the platform did not enable for the tenant
        with self.assertRaises(ConfigError):
            self._post(self.tok_a, {"action": "create", "username": "sub_bad2", "password": "secret1",
                                    "role": "operator", "channels": ["google"], "strategies": []})
        with self.assertRaises(ConfigError):
            self._post(self.tok_a, {"action": "create", "username": "sub_bad3", "password": "secret1",
                                    "role": "operator", "channels": ["facebook"], "strategies": ["auto_rules"]})

        # tenant admins only see their own customer's user group
        listing_a = self._get(self.tok_a)
        self.assertEqual({u["username"] for u in listing_a["users"]}, {"admin_a", "sub_a", "sub_a2"})
        listing_b = self._get(self.tok_b)
        self.assertEqual({u["username"] for u in listing_b["users"]}, {"admin_b"})
        listing_p = self._get(self.tok_p)
        self.assertEqual({u["username"] for u in listing_p["users"]},
                         {"admin_a", "admin_b", "owner", "sub_a", "sub_a2"})

        # cross-tenant management is rejected
        with self.assertRaises(PermissionError):
            self._post(self.tok_b, {"action": "update", "id": sub["id"], "active": False})
        # admin accounts are platform-managed: customer admin cannot reset/edit/delete other admins
        with self.assertRaises(PermissionError):
            self._post(self.tok_a, {"action": "update", "id": self.admin_b["id"], "active": False})
        # sub-user cannot manage users at all
        login = iam.authenticate(self.store, "sub_a", "secret1")
        tok_sub = iam.issue_session(self.store, login)
        with self.assertRaises(PermissionError):
            self._get(tok_sub, "/api/iam/users")
        with self.assertRaises(PermissionError):
            self._post(tok_sub, {"action": "create", "username": "sneaky", "password": "secret1",
                                 "role": "viewer"})
        with self.assertRaises(PermissionError):
            self._post(tok_sub, {"action": "update", "id": sub["id"], "role": "admin"})

        # sub-user /api/iam/me reflects narrowed grants; admin keeps tenant grants
        me_sub = self._get(tok_sub, "/api/iam/me")
        self.assertEqual(me_sub["tenant"]["allowed_channels"], ["facebook"])
        self.assertEqual(me_sub["tenant"]["allowed_strategies"], [])
        self.assertFalse(me_sub["platform"]["can_manage_users"])
        self.assertFalse(me_sub["platform"]["is_tenant_admin"])
        self.assertTrue(me_sub["tenant"]["restricted"])
        me_admin = self._get(self.tok_a, "/api/iam/me")
        self.assertEqual(me_admin["tenant"]["allowed_channels"], ["facebook", "tiktok"])
        self.assertEqual(me_admin["tenant"]["allowed_strategies"], ["report_export"])
        self.assertTrue(me_admin["platform"]["can_manage_users"])
        self.assertTrue(me_admin["platform"]["is_tenant_admin"])
        self.assertEqual([c["id"] for c in me_admin["tenant"]["features"]["channel_options"]],
                         ["facebook", "tiktok"])

    def test_tenant_admin_edits_permissions_resets_password_and_respects_boundaries(self):
        sub = self._post(self.tok_a, {"action": "create", "username": "sub_e", "password": "secret1",
                                      "role": "viewer", "channels": ["facebook"], "strategies": []})["user"]
        # update scope within tenant bounds
        upd = self._post(self.tok_a, {"action": "update", "id": sub["id"], "role": "operator",
                                      "channels": ["tiktok"], "strategies": ["report_export"]})
        self.assertEqual(upd["user"]["role"], "operator")
        # strategies selected == full tenant grant => only the channel subset is stored
        self.assertEqual(upd["user"]["feature_scope"], {"channels": ["tiktok"]})
        # once the platform enables a second strategy, the admin can narrow strategies too
        tenancy.update_tenant(self.store, self.ta["id"], features={
            "channels": ["facebook", "tiktok"], "strategies": ["report_export", "auto_rules"]})
        upd_s = self._post(self.tok_a, {"action": "update", "id": sub["id"],
                                        "channels": ["facebook", "tiktok"], "strategies": ["report_export"]})
        self.assertEqual(upd_s["user"]["feature_scope"], {"strategies": ["report_export"]})
        # widening to tenant's full set clears the restriction (inherit)
        upd2 = self._post(self.tok_a, {"action": "update", "id": sub["id"],
                                       "channels": ["facebook", "tiktok"],
                                       "strategies": ["report_export", "auto_rules"]})
        self.assertIsNone(upd2["user"]["feature_scope"])
        # cannot promote sub-user to admin or grant unopened channel
        with self.assertRaises(ConfigError):
            self._post(self.tok_a, {"action": "update", "id": sub["id"], "role": "admin"})
        with self.assertRaises(ConfigError):
            self._post(self.tok_a, {"action": "update", "id": sub["id"],
                                    "channels": ["google"], "strategies": []})
        # inactive toggle without scope keys keeps existing restriction
        self._post(self.tok_a, {"action": "update", "id": sub["id"], "channels": ["facebook"]})
        off = self._post(self.tok_a, {"action": "update", "id": sub["id"], "active": False})
        self.assertFalse(off["user"]["active"])
        self.assertEqual(off["user"]["feature_scope"], {"channels": ["facebook"]})

        # reset password revokes the sub-user's sessions, returns plaintext once
        self._post(self.tok_a, {"action": "update", "id": sub["id"], "active": True})
        tok_sub = iam.issue_session(self.store, iam.authenticate(self.store, "sub_e", "secret1"))
        with self.assertRaises(ValueError):
            self._post(self.tok_a, {"action": "reset_password", "id": sub["id"]})
        rst = self._post(self.tok_a, {"action": "reset_password", "id": sub["id"], "password": "ManualSub@2026"})
        self.assertEqual(rst["password"], "ManualSub@2026")
        self.assertIsNone(iam.user_for_token(self.store, tok_sub))
        self.assertIsNotNone(iam.authenticate(self.store, "sub_e", "ManualSub@2026"))
        # admin accounts (self or peer) cannot be reset/scope-narrowed from customer side
        with self.assertRaises(ConfigError):
            self._post(self.tok_a, {"action": "update", "id": self.admin_a["id"],
                                    "channels": ["facebook"]})
        peer = iam.create_user(self.store, username="admin_a2", password="secret1", role="admin",
                               tenant_id=self.ta["id"], scope="customer")
        for action in ({"action": "reset_password", "id": peer["id"]},
                       {"action": "update", "id": peer["id"], "active": False},
                       {"action": "delete", "id": peer["id"]}):
            with self.assertRaises(PermissionError):
                self._post(self.tok_a, action)
        # self-delete / self-deactivate blocked
        with self.assertRaises(ConfigError):
            self._post(self.tok_a, {"action": "delete", "id": self.admin_a["id"]})
        with self.assertRaises(ConfigError):
            self._post(self.tok_a, {"action": "update", "id": self.admin_a["id"], "active": False})
        # delete sub-user works and frees the username within own tenant only
        self._post(self.tok_a, {"action": "delete", "id": sub["id"]})
        self.assertIsNone(iam.get_user(self.store, sub["id"]))
        # platform super_admin keeps full management across tenants
        p_sub = self._post(self.tok_p, {"action": "create", "tenant_id": self.tb["id"],
                                        "username": "sub_b", "password": "secret1",
                                        "role": "viewer", "channels": ["facebook"], "strategies": []})
        self.assertEqual(p_sub["user"]["tenant_id"], self.tb["id"])

    def test_platform_account_is_management_only_in_api(self):
        # allowed: own identity, platform catalog/overview/tenants/management
        me = self._get(self.tok_p, "/api/iam/me")
        self.assertTrue(me["platform"]["is_platform"])
        ov = self._get(self.tok_p, "/api/platform/overview", {"days": ["30"]})
        self.assertIn("summary", ov)
        self.assertEqual(len(ov["tenants"]), 2)
        self.assertIn("tenants", self._get(self.tok_p, "/api/platform/tenants"))
        # blocked: all customer-side ad operation & data endpoints for platform accounts
        for path in ("/api/reports/summary", "/api/reports/filters", "/api/platforms",
                     "/api/platforms/facebook", "/api/platforms/facebook/test",
                     "/api/platforms/facebook/accounts", "/api/platforms/facebook/adapter/plan",
                     "/api/config", "/api/meta",
                     "/api/tasks", "/api/jobs", "/api/rules", "/api/resources", "/api/assets",
                     "/api/templates", "/api/safety/config", "/api/signals/fatigue", "/api/runs",
                     "/api/me", "/api/quotas", "/api/targets"):
            with self.assertRaises(PermissionError, msg=path) as cm:
                self._get(self.tok_p, path)
            self.assertIn("不能使用广告投放功能", str(cm.exception))
        for path, body in (("/api/run", {"document": {"tasks": []}}),
                           ("/api/preview", {"document": {"tasks": []}}),
                           ("/api/jobs/start", {"document": {"tasks": []}}),
                           ("/api/rules", {"name": "x", "config": {}}),
                           ("/api/resources", {"kind": "geo", "name": "x", "config": {}}),
                           ("/api/strategies", {"name": "x", "config": {}}),
                           ("/api/tasks", {"document": {"tasks": []}}),
                           ("/api/assets/1/delete", {}),
                           ("/api/templates", {"name": "x", "config": {}}),
                           ("/api/platforms/facebook", {"access_token": "x"}),
                           ("/api/platforms/facebook/test", {"live": False}),
                           ("/api/platforms/facebook/accounts", {"name": "x"}),
                           ("/api/platforms/facebook/adapter/plan", {"values": {}}),
                           ("/api/config", {"api_backend": "rest"}),
                           ("/api/form-to-task", {"form": {}})):
            with self.assertRaises(PermissionError, msg=path) as cm2:
                self._post(self.tok_p, body, path=path)
            self.assertIn("不能使用广告投放功能", str(cm2.exception))
        # platform_op colleague is management-only too, and keeps platform overview access
        op_user = iam.create_user(self.store, username="op_team", password="secret1",
                                  role="platform_op", scope="platform")
        tok_op = iam.issue_session(self.store, op_user)
        self.assertIn("summary", self._get(tok_op, "/api/platform/overview", {"days": ["30"]}))
        with self.assertRaises(PermissionError):
            self._get(tok_op, "/api/reports/summary")
        with self.assertRaises(PermissionError):
            self._post(tok_op, {"document": {"tasks": []}}, path="/api/run")
        # customer accounts still use the ad/data endpoints normally
        self.assertNotIn("error", self._get(self.tok_a, "/api/reports/summary"))
        self.assertNotIn("error", self._get(self.tok_a, "/api/reports/filters"))

    def test_platform_user_directory_and_audit_endpoints(self):
        # global customer user directory across all tenants (with tenant names; no platform accounts)
        d = self._get(self.tok_p, "/api/platform/users")
        pairs = {(u["username"], u["tenant_name"]) for u in d["users"]}
        self.assertIn(("admin_a", "客户A"), pairs)
        self.assertIn(("admin_b", "客户B"), pairs)
        self.assertNotIn("owner", {u["username"] for u in d["users"]})
        self.assertEqual({t["name"] for t in d["tenants"]}, {"客户A", "客户B"})
        self.assertTrue(any(r["value"] == "admin" for r in d["roles"]))
        created = self._post(self.tok_p, {"action": "create", "tenant_id": self.ta["id"],
                                          "username": "u_new", "password": "secret1", "role": "viewer"})
        self.assertEqual(created["user"]["tenant_id"], self.ta["id"])
        # customers cannot read the cross-tenant directory
        with self.assertRaises(PermissionError):
            self._get(self.tok_a, "/api/platform/users")
        # audit log: platform-only; anonymous & customer denied; limit honoured & clamped
        with self.assertRaises(PermissionError):
            self._get(None, "/api/audit")
        with self.assertRaises(PermissionError):
            self._get(self.tok_a, "/api/audit")
        aud = self._get(self.tok_p, "/api/audit", {"limit": ["3"]})
        self.assertLessEqual(len(aud["audit"]), 3)
        self.assertEqual(aud["limit"], 3)
        self.assertGreaterEqual(aud["count"], 1)
        self.assertTrue(any(x["action"] == "tenant_create" for x in self._get(self.tok_p, "/api/audit")["audit"]))
        self.assertEqual(self._get(self.tok_p, "/api/audit", {"limit": ["abc"]})["limit"], 300)
        self.assertEqual(self._get(self.tok_p, "/api/audit", {"limit": ["99999"]})["limit"], 1000)
        # platform_op can view audit + directory (management role), still no ad ops
        op_user = iam.create_user(self.store, username="op_audit", password="secret1",
                                  role="platform_op", scope="platform")
        tok_op = iam.issue_session(self.store, op_user)
        self.assertIn("audit", self._get(tok_op, "/api/audit", {"limit": ["5"]}))
        self.assertIn("users", self._get(tok_op, "/api/platform/users"))
        # doctor platform storage includes management counts for the system settings pane
        doc = self._get(self.tok_p, "/api/doctor")
        self.assertEqual(doc["storage"]["tenants"], 2)
        self.assertGreaterEqual(doc["storage"]["users"], 4)
        self.assertIn("audit", doc["storage"])

    def test_anonymous_access_only_allows_identity_probe(self):
        # 登录前唯一可访问：/api/iam/me 身份探测（不返回任何业务数据）
        me = self._get(None, "/api/iam/me")
        self.assertFalse(me["authenticated"])
        self.assertIn("bootstrap", me)
        self.assertIsNone(me.get("tenant"))
        blocked = ("/api/doctor", "/api/me", "/api/config", "/api/audit", "/api/reports/summary",
                   "/api/reports/filters", "/api/reports/trend", "/api/reports/export",
                   "/api/platforms", "/api/platforms/facebook", "/api/meta", "/api/tasks",
                   "/api/jobs", "/api/runs", "/api/rules", "/api/resources", "/api/strategies",
                   "/api/templates", "/api/assets", "/api/iam/users", "/api/iam/roles",
                   "/api/safety/config", "/api/quotas", "/api/targets", "/api/signals/fatigue",
                   "/api/creative/labels", "/api/platform/overview", "/api/platform/tenants",
                   "/api/platform/users", "/api/platform/staff", "/api/platform/settings")
        for path in blocked:
            with self.assertRaises(PermissionError, msg=path) as cm:
                self._get(None, path)
            self.assertIn("请先登录", str(cm.exception))
        for path, body in (("/api/tasks", {"document": {}}),
                           ("/api/jobs/start", {"document": {"tasks": []}}),
                           ("/api/run", {"document": {"tasks": []}}),
                           ("/api/preview", {"document": {"tasks": []}}),
                           ("/api/reports/demo", {}),
                           ("/api/rules", {"name": "x", "config": {}}),
                           ("/api/iam/users", {"action": "create", "username": "x", "password": "secret1"})):
            with self.assertRaises(PermissionError, msg=path) as cm2:
                self._post(None, body, path=path)
            self.assertIn("请先登录", str(cm2.exception))
        # 登录后同一批接口恢复可用（客户管理员）
        self.assertNotIn("error", self._get(self.tok_a, "/api/iam/users"))
        self.assertNotIn("error", self._get(self.tok_a, "/api/reports/filters"))

    def test_audit_logs_are_scoped_per_customer_and_record_actor(self):
        # platform admin creates a customer user -> attributed to that customer with actor recorded
        created = self._post(self.tok_p, {"action": "create", "tenant_id": self.ta["id"],
                                          "username": "aud_u", "password": "secret1", "role": "viewer"},
                             path="/api/platform/users")
        uid = created["user"]["id"]
        # customer admin acts on its own sub-user -> also attributed to the same customer
        self._post(self.tok_a, {"action": "reset_password", "id": uid, "password": "Manual@456"})
        # a sub-user's own request carries its actor + tenant context into the audit log
        sub = iam.create_user(self.store, username="aud_sub", password="secret1", role="operator",
                              tenant_id=self.ta["id"], scope="customer")
        h = _FakeHandler(iam.issue_session(self.store, sub))
        who = self.webui.ConsoleHandler._current_user(h)
        self.assertEqual(who["username"], "aud_sub")
        self.store.audit("job_cancel", "job", 999)
        # customer-scoped listing: only tenant A, includes platform-op actions + customer admin + sub-user
        d = self._get(self.tok_p, "/api/audit", {"limit": ["100"], "tenant_id": [str(self.ta["id"])]})
        self.assertEqual(d["tenant_id"], self.ta["id"])
        self.assertTrue(d["audit"])
        self.assertTrue(all(int(r["tenant_id"]) == self.ta["id"] for r in d["audit"]))
        acts = {(r["action"], r["actor"]) for r in d["audit"]}
        self.assertIn(("user_create", "owner"), acts)
        self.assertIn(("user_reset_password", "admin_a"), acts)
        self.assertIn(("job_cancel", "aud_sub"), acts)
        self.assertFalse(any(r["action"] == "tenant_create" and str(r["object_id"]) == str(self.tb["id"])
                             for r in d["audit"]))
        # menu metadata: every tenant listed with user_count / audit_count
        menu = {t["id"]: t for t in d["tenants"]}
        self.assertGreaterEqual(menu[self.ta["id"]]["user_count"], 3)
        self.assertGreaterEqual(menu[self.ta["id"]]["audit_count"], 3)
        self.assertIn(self.tb["id"], menu)
        self.assertGreaterEqual(menu[self.tb["id"]]["audit_count"], 2)
        # tenant 0 ("platform-level") bucket selectable separately; tenant B only shows its own events
        d0 = self._get(self.tok_p, "/api/audit", {"limit": ["100"], "tenant_id": ["0"]})
        self.assertTrue(all(int(r["tenant_id"]) == 0 for r in d0["audit"]))
        self.assertGreaterEqual(d0["platform_count"], 1)
        db = self._get(self.tok_p, "/api/audit", {"limit": ["100"], "tenant_id": [str(self.tb["id"])]})
        self.assertTrue(db["audit"])
        self.assertTrue(all(int(r["tenant_id"]) == self.tb["id"] for r in db["audit"]))
        self.assertFalse(any(r["action"] == "job_cancel" or r["actor"] == "admin_a" for r in db["audit"]))
        with self.assertRaises(ConfigError):
            self._get(self.tok_p, "/api/audit", {"tenant_id": ["abc"]})

    def test_platform_business_settings_and_password_endpoints(self):
        # defaults + platform business info (read-only) for super admin
        d = self._get(self.tok_p, "/api/platform/settings")
        self.assertEqual(d["settings"]["plan"], "meta")
        self.assertEqual(d["settings"]["channels"], ["facebook"])
        self.assertEqual(d["settings"]["strategies"], ["report_export"])
        self.assertEqual(d["settings"]["limits"], {"max_users": 0, "max_accounts": 0})
        self.assertEqual(d["settings"]["expires_days"], 0)
        info = d["info"]
        self.assertEqual(info["tenants_total"], 2)
        self.assertEqual(info["tenants_active"], 2)
        self.assertEqual(info["customer_users"], 2)
        self.assertEqual(info["platform_users"], 1)
        self.assertEqual((info["channels_total"], info["strategies_total"], info["plans_total"]), (8, 9, 4))
        self.assertIn("db_bytes", info)
        self.assertGreaterEqual(info["audit_count"], 1)

        # customer & anonymous cannot read platform settings
        with self.assertRaises(PermissionError):
            self._get(self.tok_a, "/api/platform/settings")
        with self.assertRaises(PermissionError):
            self._get(None, "/api/platform/settings")

        # platform_op may READ defaults (manage.tenants) but cannot modify them
        op_user = iam.create_user(self.store, username="op_settings", password="secret1",
                                  role="platform_op", scope="platform")
        tok_op = iam.issue_session(self.store, op_user)
        self.assertEqual(self._get(tok_op, "/api/platform/settings")["settings"]["plan"], "meta")
        with self.assertRaises(PermissionError):
            self._post(tok_op, {"action": "save", "settings": {"plan": "pro"}}, path="/api/platform/settings")
        with self.assertRaises(PermissionError):
            self._post(self.tok_a, {"action": "save", "settings": {"plan": "pro"}}, path="/api/platform/settings")

        # super admin saves defaults; response + subsequent GET normalized & persisted
        saved = self._post(self.tok_p, {"action": "save", "settings": {
            "plan": "growth", "channels": ["facebook", "tiktok"],
            "strategies": ["resource_pools", "report_export", "bogus"],
            "limits": {"max_users": 8, "max_accounts": 4}, "expires_days": 45,
        }}, path="/api/platform/settings")
        self.assertEqual(saved["settings"]["plan"], "growth")
        self.assertEqual(saved["settings"]["strategies"], ["resource_pools", "report_export"])
        self.assertEqual(saved["settings"]["expires_days"], 45)
        d2 = self._get(self.tok_p, "/api/platform/settings")
        self.assertEqual(d2["settings"]["channels"], ["facebook", "tiktok"])
        self.assertEqual(d2["settings"]["limits"], {"max_users": 8, "max_accounts": 4})
        self.assertTrue(any(a["action"] == "platform_settings_save" for a in self.store.list_audit(20)))
        reset = self._post(self.tok_p, {"action": "reset"}, path="/api/platform/settings")
        self.assertEqual(reset["settings"], tenancy.DEFAULT_PLATFORM_SETTINGS)
        with self.assertRaises(ConfigError):
            self._post(self.tok_p, {"action": "unknown"}, path="/api/platform/settings")

        # self-service password change: verifies current password, keeps caller session, revokes others
        other_tok = iam.issue_session(self.store, self.platform)
        with self.assertRaises(ValueError) as cm:
            self._post(self.tok_p, {"old_password": "wrong", "new_password": "NewPass@2026"},
                       path="/api/platform/password")
        self.assertIn("当前密码不正确", str(cm.exception))
        with self.assertRaises(ValueError):
            self._post(self.tok_p, {"old_password": "secret1", "new_password": "123"},
                       path="/api/platform/password")
        with self.assertRaises(ValueError):
            self._post(self.tok_p, {"old_password": "secret1", "new_password": "secret1"},
                       path="/api/platform/password")
        res = self._post(self.tok_p, {"old_password": "secret1", "new_password": "NewPass@2026"},
                         path="/api/platform/password")
        self.assertTrue(res["ok"])
        self.assertIsNone(iam.authenticate(self.store, "owner", "secret1"))
        self.assertIsNotNone(iam.authenticate(self.store, "owner", "NewPass@2026"))
        self.assertIsNone(iam.user_for_token(self.store, other_tok))
        self.assertIsNotNone(iam.user_for_token(self.store, self.tok_p))
        self.assertTrue(any(a["action"] == "user_change_password" for a in self.store.list_audit(20)))
        # platform_op can change its own password too; customers cannot use this endpoint
        op_tok = iam.issue_session(self.store, iam.authenticate(self.store, "op_settings", "secret1"))
        self.assertTrue(self._post(op_tok, {"old_password": "secret1", "new_password": "OpNew@2026"},
                                   path="/api/platform/password")["ok"])
        self.assertIsNotNone(iam.authenticate(self.store, "op_settings", "OpNew@2026"))
        with self.assertRaises(PermissionError):
            self._post(self.tok_a, {"old_password": "secret1", "new_password": "CustNew@2026"},
                       path="/api/platform/password")


if __name__ == "__main__":
    unittest.main()
