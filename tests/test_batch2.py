"""Batch 2 (XMP-inspired): drama archive + scheduled report snapshots."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from overdrive import appstore, iam, tenancy, webui  # noqa: E402


class _Handler(webui.ConsoleHandler):
    """In-process handler double (no socket)."""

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

    def body_text(self):
        return self.wfile.getvalue().decode("utf-8")


class Batch2Tests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.ledger = Path(self.td.name) / "runs"
        self.store = appstore.LocalStore(Path(self.td.name) / "b2.db")
        self._orig_store = webui.STORE
        webui.STORE = self.store
        webui.LOGIN_THROTTLE.clear()
        self._settings_patch = mock.patch.object(
            webui, "_settings", return_value=SimpleNamespace(ledger_dir=str(self.ledger)))
        self._settings_patch.start()
        self.ta = tenancy.create_tenant(self.store, name="剧目客户A",
                                        features={"channels": ["facebook"],
                                                  "strategies": ["report_export"],
                                                  "limits": {"max_users": 5, "max_accounts": 3}})
        self.tb = tenancy.create_tenant(self.store, name="剧目客户B",
                                        features={"channels": ["facebook"]})
        self.admin_a = iam.create_user(self.store, username="d_admin_a", password="secret1",
                                       role="admin", tenant_id=self.ta["id"], scope="customer")
        self.op_a = iam.create_user(self.store, username="d_op_a", password="secret1",
                                    role="operator", tenant_id=self.ta["id"], scope="customer")
        self.viewer_a = iam.create_user(self.store, username="d_view_a", password="secret1",
                                        role="viewer", tenant_id=self.ta["id"], scope="customer")
        self.admin_b = iam.create_user(self.store, username="d_admin_b", password="secret1",
                                       role="admin", tenant_id=self.tb["id"], scope="customer")
        self.tok_a = iam.issue_session(self.store, self.op_a)
        self.tok_admin = iam.issue_session(self.store, self.admin_a)
        self.tok_view = iam.issue_session(self.store, self.viewer_a)
        self.tok_b = iam.issue_session(self.store, self.admin_b)
        self._acc_patch = mock.patch.object(webui, "_platform_accounts_raw", return_value=[
            {"platform": "facebook", "record_id": "r1", "primary": "act_a1",
             "tenant_id": self.ta["id"], "name": "A"},
            {"platform": "facebook", "record_id": "r2", "primary": "act_b1",
             "tenant_id": self.tb["id"], "name": "B"},
        ])
        self._acc_patch.start()

    def tearDown(self):
        self._acc_patch.stop()
        self._settings_patch.stop()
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

    def _insight(self, entity_name, *, spend, conversions, revenue, date="2026-12-18",
                 account="act_a1", entity_id="c1"):
        self.store.upsert_insight({
            "account_id": account, "date": date, "level": "campaign", "entity_id": entity_id,
            "entity_name": entity_name, "parent_id": "", "spend": spend, "impressions": 10000,
            "clicks": 200, "conversions": conversions, "revenue": revenue, "currency": "USD",
            "platform": "facebook", "entity_created_at": None, "updated_at": appstore.now_str(),
            "reach": 5000, "frequency": 2.0, "cpm": 10.0,
        })

    # ---- dramas ---------------------------------------------------------
    def test_drama_crud_validation_and_audit(self):
        h = self._post(self.tok_a, "/api/dramas", {
            "action": "create", "name": "热剧A", "short_name": "RA",
            "package_name": "com.x.a", "landing_page": "https://x",
            "target_cpa": "8.5", "target_roas": "1.2", "note": "东南亚",
        })
        self.assertEqual(h.status, 200)
        d = h.json()["drama"]
        self.assertEqual((d["name"], d["status"], int(d["tenant_id"])), ("热剧A", "active", self.ta["id"]))
        self.assertAlmostEqual(d["target_cpa"], 8.5)
        self.assertAlmostEqual(d["target_roas"], 1.2)

        with self.assertRaises(webui.ConfigError):  # duplicate name
            self._post(self.tok_a, "/api/dramas", {"action": "create", "name": "热剧A"})
        with self.assertRaises(webui.ConfigError):  # empty name
            self._post(self.tok_a, "/api/dramas", {"action": "create", "name": "  "})
        with self.assertRaises(webui.ConfigError):  # bad status
            self._post(self.tok_a, "/api/dramas", {"action": "create", "name": "B", "status": "netflix"})
        with self.assertRaises(webui.ConfigError):  # bad number
            self._post(self.tok_a, "/api/dramas", {"action": "create", "name": "C", "target_cpa": "abc"})

        # update
        up = self._post(self.tok_a, "/api/dramas", {
            "action": "update", "id": d["id"], "status": "paused", "target_cpa": "9.9"}).json()["drama"]
        self.assertEqual(up["status"], "paused")
        self.assertAlmostEqual(up["target_cpa"], 9.9)

        # viewer may read but not write
        self.assertEqual(len(self._get(self.tok_view, "/api/dramas").json()["dramas"]), 1)
        with self.assertRaises(PermissionError):
            self._post(self.tok_view, "/api/dramas", {"action": "create", "name": "X"})

        # other tenant cannot see or touch it
        self.assertEqual(self._get(self.tok_b, "/api/dramas").json()["dramas"], [])
        with self.assertRaises(PermissionError):
            self._post(self.tok_b, "/api/dramas", {"action": "update", "id": d["id"], "note": "x"})
        with self.assertRaises(PermissionError):
            self._post(self.tok_b, "/api/dramas", {"action": "delete", "id": d["id"]})

        # delete
        self.assertTrue(self._post(self.tok_a, "/api/dramas", {"action": "delete", "id": d["id"]}).json()["deleted"])
        self.assertEqual(self._get(self.tok_a, "/api/dramas").json()["dramas"], [])
        actions = [a["action"] for a in self.store.list_audit(50)]
        for act in ("drama_create", "drama_update", "drama_delete"):
            self.assertIn(act, actions)

    def test_drama_metrics_follow_project_marker_and_list_unlinked(self):
        self._insight("首发_#热剧A", spend=100, conversions=10, revenue=150, entity_id="c1")
        self._insight("测试_#未建档剧", spend=50, conversions=5, revenue=30, entity_id="c2")
        self._post(self.tok_a, "/api/dramas", {"action": "create", "name": "热剧A"})
        data = self._get(self.tok_a, "/api/dramas").json()
        drama = next(d for d in data["dramas"] if d["name"] == "热剧A")
        self.assertEqual(drama["metrics"]["spend"], 100.0)
        self.assertEqual(drama["metrics"]["conversions"], 10.0)
        self.assertAlmostEqual(drama["metrics"]["roas"], 1.5)
        self.assertEqual(drama["metrics"]["impressions"], 10000)
        self.assertEqual([u["key"] for u in data["unlinked"]], ["未建档剧"])
        self.assertEqual(data["unlinked"][0]["spend"], 50.0)
        # tenant B sees neither the drama nor the tenant-A markers
        db = self._get(self.tok_b, "/api/dramas").json()
        self.assertEqual(db["dramas"], [])
        self.assertEqual(db["unlinked"], [])

    # ---- scheduled reports ---------------------------------------------
    def _save_schedule(self, token, **kw):
        body = {"action": "save", "name": "日报-按日", "group_by": "date", "days": 7,
                "platform": "", "cadence_minutes": 60}
        body.update(kw)
        return self._post(token, "/api/reports/schedules", body).json()["schedule"]

    def test_schedule_validation_crud_and_permissions(self):
        s = self._save_schedule(self.tok_a)
        self.assertEqual(int(s["tenant_id"]), self.ta["id"])
        self.assertEqual(int(s["enabled"]), 1)
        self.assertEqual(int(s["cadence_minutes"]), 60)

        clamped = self._save_schedule(self.tok_a, name="超长", days=999)
        self.assertEqual(clamped["days"], 90)
        for bad in ({"group_by": "bogus"}, {"cadence_minutes": 45}, {"platform": "myspace"}):
            with self.assertRaises(webui.ConfigError):
                self._save_schedule(self.tok_a, **bad)
        with self.assertRaises(webui.ConfigError):
            self._save_schedule(self.tok_a, name="")
        # viewer cannot manage schedules; tenant without report_export strategy is blocked
        with self.assertRaises(PermissionError):
            self._save_schedule(self.tok_view, name="v")
        with self.assertRaises(PermissionError):
            self._save_schedule(self.tok_b, name="b")
        # cross-tenant toggle/delete denied
        with self.assertRaises(PermissionError):
            self._post(self.tok_b, "/api/reports/schedules", {"action": "toggle", "id": s["id"], "enabled": False})
        with self.assertRaises(PermissionError):
            self._post(self.tok_b, "/api/reports/schedules", {"action": "delete", "id": s["id"]})

        off = self._post(self.tok_a, "/api/reports/schedules", {"action": "toggle", "id": s["id"], "enabled": False}).json()["schedule"]
        self.assertEqual(int(off["enabled"]), 0)
        self.assertEqual(len(self._get(self.tok_a, "/api/reports/schedules").json()["schedules"]), 2)
        with self.assertRaises(PermissionError):  # tenant B has no report_export strategy
            self._get(self.tok_b, "/api/reports/schedules")
        self.assertTrue(self._post(self.tok_a, "/api/reports/schedules", {"action": "delete", "id": s["id"]}).json()["deleted"])

    def test_schedule_run_writes_snapshot_notifies_and_downloads(self):
        self._insight("首发_#热剧A", spend=100, conversions=10, revenue=150)
        s = self._save_schedule(self.tok_a, name="日报")
        h = self._post(self.tok_a, "/api/reports/schedules", {"action": "run", "id": s["id"]})
        self.assertEqual(h.status, 200)
        res = h.json()
        self.assertTrue(res["ran"])
        self.assertRegex(res["file"], rf"^t{self.ta['id']}-s{s['id']}-\d{{8}}-\d{{6}}\.csv$")
        self.assertGreaterEqual(res["rows"], 1)
        snap = self.ledger / "reports" / res["file"]
        self.assertTrue(snap.is_file())
        text = snap.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("\ufeff"))
        self.assertIn("spend", text.splitlines()[0])

        # last_run_at updated + notification emitted for the tenant
        again = [x for x in self._get(self.tok_a, "/api/reports/schedules").json()["schedules"]
                 if x["id"] == s["id"]][0]
        self.assertTrue(again["last_run_at"])
        notes = self.store.list_notifications(self.ta["id"])
        self.assertTrue(any(n["kind"] == "report" and "定时报表已生成" in n["title"] for n in notes))

        # snapshots listed for tenant A only
        listed = self._get(self.tok_a, "/api/reports/schedules").json()["snapshots"]
        self.assertIn(res["file"], [f["file"] for f in listed])
        with self.assertRaises(PermissionError):  # tenant B has no report_export strategy
            self._get(self.tok_b, "/api/reports/schedules")

        # download (same tenant ok, other tenant denied, bad name rejected)
        dl = self._get(self.tok_a, "/api/reports/schedules/download", {"file": [res["file"]]})
        self.assertEqual(dl.status, 200)
        self.assertTrue(dl.body_text().startswith("\ufeff"))
        with self.assertRaises(PermissionError):
            self._get(self.tok_b, "/api/reports/schedules/download", {"file": [res["file"]]})
        with self.assertRaises(webui.ConfigError):
            self._get(self.tok_a, "/api/reports/schedules/download", {"file": ["../addesk.db"]})
        self.assertIn("report_schedule_run", [a["action"] for a in self.store.list_audit(50)])

    def test_due_logic_and_background_runner(self):
        self.assertTrue(webui._schedule_due({"enabled": 1, "last_run_at": "", "cadence_minutes": 60}))
        now = datetime(2026, 12, 19, 12, 0, 0)
        self.assertFalse(webui._schedule_due(
            {"enabled": 1, "last_run_at": "2026-12-19 11:30:00", "cadence_minutes": 60}, now))
        self.assertTrue(webui._schedule_due(
            {"enabled": 1, "last_run_at": "2026-12-19 10:50:00", "cadence_minutes": 60}, now))
        self.assertFalse(webui._schedule_due(
            {"enabled": 0, "last_run_at": "", "cadence_minutes": 60}, now))

        s = self._save_schedule(self.tok_a, name="定时A", cadence_minutes=30)
        self.store.touch_report_schedule_run(s["id"], (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"))
        self.assertEqual(webui.run_due_report_schedules(), 1)
        self.assertEqual(webui.run_due_report_schedules(), 0)  # just ran -> not due again
        snaps = self._get(self.tok_a, "/api/reports/schedules").json()["snapshots"]
        self.assertEqual(len(snaps), 1)


if __name__ == "__main__":
    unittest.main()
