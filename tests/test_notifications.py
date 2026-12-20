"""Notification center: store helpers, tenant scoping, API and emitters."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from overdrive import appstore, iam, jobs, tenancy, webui  # noqa: E402


class _Handler(webui.ConsoleHandler):
    request_version = "HTTP/1.1"

    def __init__(self, token=None):
        self.headers = {"X-Session": token} if token else {}
        self.path = "/"
        self.rfile = io.BytesIO(b"")
        self.wfile = io.BytesIO()
        self.status = None
        self.sent_headers = []
        self._headers_buffer = []

    def send_response(self, code, message=None):
        self.status = code

    def send_header(self, k, v):
        self.sent_headers.append((k, v))

    def flush_headers(self):
        pass

    def end_headers(self):
        pass

    def log_message(self, *a):
        pass

    def json(self):
        return json.loads(self.wfile.getvalue().decode("utf-8"))


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = appstore.LocalStore(Path(self.td.name) / "notif.db")
        self._orig_store = webui.STORE
        webui.STORE = self.store
        webui.LOGIN_THROTTLE.clear()
        self.tenant = tenancy.create_tenant(self.store, name="通知租户",
                                            features={"channels": ["facebook"],
                                                      "limits": {"max_users": 3, "max_accounts": 2}})
        self.admin = iam.create_user(self.store, username="nadmin", password="secret1",
                                     role="admin", tenant_id=self.tenant["id"], scope="customer")
        self.viewer = iam.create_user(self.store, username="nviewer", password="secret1",
                                      role="viewer", tenant_id=self.tenant["id"], scope="customer")
        self.tok_admin = iam.issue_session(self.store, self.admin)
        self.tok_viewer = iam.issue_session(self.store, self.viewer)

    def tearDown(self):
        webui.LOGIN_THROTTLE.clear()
        webui.STORE = self._orig_store
        self.store.close()
        self.td.cleanup()

    def _get(self, token, path, query=None):
        h = _Handler(token)
        webui.ConsoleHandler._api_get(h, path, query or {})
        return h

    def _post(self, token, path, body):
        h = _Handler(token)
        webui.ConsoleHandler._api_post(h, path, body)
        return h

    # ---- store ---------------------------------------------------------
    def test_store_add_list_unread_and_mark_read(self):
        a = self.store.add_notification(tenant_id=7, kind="job", title="任务完成：A", body="成功 3")
        b = self.store.add_notification(tenant_id=7, kind="rule", title="规则命中：B")
        other = self.store.add_notification(tenant_id=8, kind="job", title="别的租户")
        self.assertTrue(a and b and other)
        self.assertEqual(self.store.unread_notification_count(7), 2)
        self.assertEqual(self.store.unread_notification_count(8), 1)
        listed = self.store.list_notifications(7)
        self.assertEqual([n["title"] for n in listed], ["规则命中：B", "任务完成：A"])  # newest first
        # single mark-read
        self.assertEqual(self.store.mark_notifications_read(7, ids=[a]), 1)
        self.assertEqual(self.store.unread_notification_count(7), 1)
        self.assertEqual([n["id"] for n in self.store.list_notifications(7, status="unread")], [b])
        self.assertEqual([n["id"] for n in self.store.list_notifications(7, status="read")], [a])
        # tenant 8 untouched
        self.assertEqual(self.store.unread_notification_count(8), 1)
        # mark all
        self.assertEqual(self.store.mark_notifications_read(7), 1)
        self.assertEqual(self.store.unread_notification_count(7), 0)
        # empty title is ignored
        self.assertEqual(self.store.add_notification(tenant_id=7, title="  "), 0)

    def test_store_prunes_old_rows_per_tenant(self):
        keep = appstore.LocalStore._NOTIFICATION_KEEP
        for i in range(keep + 5):
            self.store.add_notification(tenant_id=42, title=f"n{i}")
        total = self.store._q("SELECT COUNT(*) AS n FROM notifications WHERE tenant_id = 42")[0]["n"]
        self.assertEqual(int(total), keep)
        titles = [n["title"] for n in self.store.list_notifications(42, limit=100)]
        self.assertEqual(len(titles), 100)  # list is capped at 100 per call
        self.assertEqual(titles[0], f"n{keep + 4}")
        self.assertNotIn("n0", titles)

    # ---- API -----------------------------------------------------------
    def test_api_scoped_to_tenant_and_supports_status_filter(self):
        self.store.add_notification(tenant_id=self.tenant["id"], kind="job", title="本租户通知")
        self.store.add_notification(tenant_id=self.tenant["id"] + 99, kind="job", title="他人通知")
        h = self._get(self.tok_viewer, "/api/notifications")
        self.assertEqual(h.status, 200)
        data = h.json()
        self.assertEqual(data["unread"], 1)
        self.assertEqual([n["title"] for n in data["notifications"]], ["本租户通知"])
        # viewer (read-only role) may mark as read
        h2 = self._post(self.tok_viewer, "/api/notifications", {"action": "read_all"})
        self.assertEqual(h2.status, 200)
        self.assertEqual(h2.json()["unread"], 0)
        # unread filter now empty; read filter has the item
        self.assertEqual(self._get(self.tok_viewer, "/api/notifications", {"status": ["unread"]}).json()["notifications"], [])
        self.assertEqual(len(self._get(self.tok_viewer, "/api/notifications", {"status": ["read"]}).json()["notifications"]), 1)
        with self.assertRaises(webui.ConfigError):
            self._get(self.tok_viewer, "/api/notifications", {"status": ["bogus"]})
        with self.assertRaises(webui.ConfigError):
            self._post(self.tok_viewer, "/api/notifications", {"action": "bogus"})

    def test_api_requires_login(self):
        with self.assertRaises(PermissionError):
            self._get(None, "/api/notifications")
        with self.assertRaises(PermissionError):
            self._post(None, "/api/notifications", {"action": "read_all"})

    def test_platform_staff_can_read_platform_bucket(self):
        staff = iam.create_user(self.store, username="boss", password="secret1",
                                role="super_admin", scope="platform")
        tok = iam.issue_session(self.store, staff)
        self.store.add_notification(tenant_id=0, kind="system", title="平台级通知")
        self.store.add_notification(tenant_id=self.tenant["id"], kind="job", title="租户通知")
        self.assertTrue(webui._platform_mgmt_endpoint("/api/notifications"))
        data = self._get(tok, "/api/notifications").json()
        self.assertEqual([n["title"] for n in data["notifications"]], ["平台级通知"])

    # ---- emitters ------------------------------------------------------
    def test_job_finish_emits_notification_for_job_tenant(self):
        jm = jobs.JobManager(None, app_store=self.store)
        jm._notify_finished({"id": 1, "name": "测剧A-CBO", "status": "success", "success": 2,
                             "failed": 0, "total": 2, "tenant_id": self.tenant["id"],
                             "remark": "", "live": False})
        jm._notify_finished({"id": 2, "name": "测剧B", "status": "failed", "success": 0,
                             "failed": 1, "total": 1, "tenant_id": self.tenant["id"],
                             "remark": "权限不足", "live": True})
        items = self.store.list_notifications(self.tenant["id"])
        self.assertEqual(len(items), 2)
        self.assertIn("任务失败：测剧B", [n["title"] for n in items])
        fail = next(n for n in items if n["title"].startswith("任务失败"))
        self.assertEqual(fail["kind"], "job")
        self.assertIn("live", fail["body"])
        self.assertEqual(fail["link"], "#jobs")
        ok = next(n for n in items if n["title"].startswith("任务完成"))
        self.assertIn("成功 2 · 失败 0 · 共 2", ok["body"])

    def test_password_reset_emits_security_notification(self):
        iam.reset_password(self.store, self.viewer["id"], "NewPass@2026")
        items = self.store.list_notifications(self.tenant["id"])
        self.assertTrue(any(n["kind"] == "security" and "nviewer" in n["title"] for n in items))


if __name__ == "__main__":
    unittest.main()
