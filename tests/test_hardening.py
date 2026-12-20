"""Regression tests for the hardening pass.

Covers: session idle expiry, login/bootstrap throttling, JSON body cap,
traceback-free 500 responses, CSP header, static-directory traversal guard,
and the versioned PBKDF2 hash format with transparent legacy upgrade.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from overdrive import appstore, iam, tenancy, webui  # noqa: E402


class _Handler(webui.ConsoleHandler):
    """In-process handler double: never touches a real socket."""

    request_version = "HTTP/1.1"

    def __init__(self, token=None, headers=None, body=b""):
        merged = {"X-Session": token} if token else {}
        if headers:
            merged.update(headers)
        self.headers = merged
        self.path = "/"
        self.rfile = io.BytesIO(body)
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


class HardeningTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.store = appstore.LocalStore(Path(self.td.name) / "hardening.db")
        self._orig_store = webui.STORE
        webui.STORE = self.store
        webui.LOGIN_THROTTLE.clear()
        self.tenant = tenancy.create_tenant(self.store, name="加固租户",
                                            features={"channels": ["facebook"]})

    def tearDown(self):
        webui.LOGIN_THROTTLE.clear()
        webui.STORE = self._orig_store
        self.store.close()
        self.td.cleanup()

    def _user(self, username="cadmin", role="admin", scope="customer"):
        if scope == "platform":
            return iam.create_user(self.store, username=username, password="secret1",
                                   role=role, scope="platform")
        return iam.create_user(self.store, username=username, password="secret1",
                               role=role, tenant_id=self.tenant["id"], scope="customer")

    def _backdate_session(self, token, seconds):
        old = (datetime.now() - timedelta(seconds=seconds)).strftime("%Y-%m-%d %H:%M:%S")
        self.store._exec("UPDATE sessions SET last_seen = ? WHERE token = ?", (old, token))

    # ---- sessions -----------------------------------------------------
    def test_customer_session_expires_after_idle_window(self):
        u = self._user()
        tok = iam.issue_session(self.store, u)
        self.assertEqual(iam.user_for_token(self.store, tok)["id"], u["id"])
        self._backdate_session(tok, iam.SESSION_IDLE_SECONDS + 60)
        self.assertIsNone(iam.user_for_token(self.store, tok))
        self.assertEqual(self.store._q("SELECT 1 FROM sessions WHERE token = ?", (tok,)), [])
        self.assertTrue(any(a["action"] == "session_expired" for a in self.store.list_audit(20)))

    def test_platform_session_has_shorter_idle_window(self):
        staff = self._user("boss", role="super_admin", scope="platform")
        tok = iam.issue_session(self.store, staff)
        self._backdate_session(tok, iam.PLATFORM_SESSION_IDLE_SECONDS + 5)
        self.assertIsNone(iam.user_for_token(self.store, tok))
        tok2 = iam.issue_session(self.store, staff)
        self._backdate_session(tok2, iam.PLATFORM_SESSION_IDLE_SECONDS - 600)
        self.assertEqual(iam.user_for_token(self.store, tok2)["id"], staff["id"])

    def test_active_session_is_touched_and_stays_valid(self):
        u = self._user("touch")
        tok = iam.issue_session(self.store, u)
        self._backdate_session(tok, iam.SESSION_IDLE_SECONDS - 3600)
        self.assertIsNotNone(iam.user_for_token(self.store, tok))
        seen = self.store._q("SELECT last_seen FROM sessions WHERE token = ?", (tok,))[0]["last_seen"]
        age = (datetime.now() - datetime.strptime(seen, "%Y-%m-%d %H:%M:%S")).total_seconds()
        self.assertLess(age, 60)
        self.assertIsNotNone(iam.user_for_token(self.store, tok))

    # ---- login / bootstrap throttling ----------------------------------
    def _login(self, username, password):
        h = _Handler()
        webui.ConsoleHandler._api_post(h, "/api/iam/login",
                                       {"username": username, "password": password})
        return h

    def test_login_is_throttled_after_repeated_failures(self):
        self._user("victim", role="viewer")
        for _ in range(webui.LOGIN_THROTTLE.limit):
            self.assertEqual(self._login("victim", "wrong").status, 401)
        blocked = self._login("victim", "secret1")
        self.assertEqual(blocked.status, 429)
        self.assertIn("频繁", blocked.json()["error"])
        # a different username is not blocked by this counter
        self.assertEqual(self._login("someone_else", "x").status, 401)

    def test_successful_login_resets_failure_counter(self):
        self._user("recovers", role="viewer")
        for _ in range(webui.LOGIN_THROTTLE.limit - 1):
            self.assertEqual(self._login("recovers", "wrong").status, 401)
        self.assertEqual(self._login("recovers", "secret1").status, 200)
        for _ in range(webui.LOGIN_THROTTLE.limit - 1):
            self.assertEqual(self._login("recovers", "wrong").status, 401)

    def test_bootstrap_is_throttled(self):
        h = _Handler()
        webui.ConsoleHandler._api_post(h, "/api/iam/bootstrap", {"username": "root", "password": "secret1"})
        self.assertEqual(h.status, 200)
        for _ in range(webui.LOGIN_THROTTLE.limit - 1):
            h = _Handler()
            webui.ConsoleHandler._api_post(h, "/api/iam/bootstrap", {"username": "root2", "password": "secret1"})
            self.assertEqual(h.status, 400)
        h = _Handler()
        webui.ConsoleHandler._api_post(h, "/api/iam/bootstrap", {"username": "root3", "password": "secret1"})
        self.assertEqual(h.status, 429)

    # ---- request body limits ------------------------------------------
    def test_json_body_size_is_capped(self):
        h = _Handler(headers={"Content-Length": str(webui.MAX_JSON_BODY + 1)})
        with self.assertRaises(webui.PayloadTooLarge):
            webui.ConsoleHandler._body(h)
        # end-to-end through do_POST -> 413 JSON
        h = _Handler(headers={"Content-Length": str(webui.MAX_JSON_BODY + 1)})
        h.path = "/api/iam/login"
        webui.ConsoleHandler.do_POST(h)
        self.assertEqual(h.status, 413)
        self.assertIn("过大", h.json()["error"])

    def test_negative_content_length_rejected(self):
        h = _Handler(headers={"Content-Length": "-5"})
        with self.assertRaises((webui.ConfigError, ValueError)):
            webui.ConsoleHandler._body(h)

    # ---- error responses ----------------------------------------------
    def test_internal_error_hides_traceback(self):
        h = _Handler()
        h.path = "/api/boom"

        def boom(*_a, **_k):
            raise RuntimeError("secret-internal-detail")

        h._api_get = boom
        with mock.patch.object(sys, "stderr", io.StringIO()) as err:
            webui.ConsoleHandler.do_GET(h)
        self.assertEqual(h.status, 500)
        payload = h.json()
        self.assertEqual(payload["error"], "服务器内部错误，请稍后重试")
        self.assertIn("ref", payload)
        body_text = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("secret-internal-detail", body_text)
        self.assertNotIn("trace", payload)
        self.assertNotIn("Traceback", body_text)
        # the detail is logged server-side only
        self.assertIn("secret-internal-detail", err.getvalue())
        self.assertIn("internal error", err.getvalue())

    # ---- security headers ----------------------------------------------
    def test_security_headers_include_csp(self):
        h = _Handler()
        webui.ConsoleHandler.end_headers(h)
        headers = {k.lower(): v for k, v in h.sent_headers}
        csp = headers.get("content-security-policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("x-frame-options"), "SAMEORIGIN")

    # ---- static files --------------------------------------------------
    def test_static_rejects_traversal_but_serves_assets(self):
        h = _Handler()
        webui.ConsoleHandler._static(h, "/../config.json")
        self.assertEqual(h.status, 404)
        h2 = _Handler()
        webui.ConsoleHandler._static(h2, "/theme.js")
        self.assertEqual(h2.status, 200)
        self.assertIn("javascript", {k.lower(): v for k, v in h2.sent_headers}.get("content-type", ""))

    # ---- password hashing ----------------------------------------------
    def test_password_hash_is_versioned_with_current_cost(self):
        u = self._user("hash_u", role="viewer")
        stored = self.store._q("SELECT pass_hash FROM users WHERE id = ?", (u["id"],))[0]["pass_hash"]
        parts = stored.split("$")
        self.assertEqual(parts[0], "pbkdf2")
        self.assertEqual(int(parts[1]), iam.PBKDF2_ITERATIONS)
        self.assertGreaterEqual(iam.PBKDF2_ITERATIONS, 600_000)
        self.assertIsNotNone(iam.authenticate(self.store, "hash_u", "secret1"))
        self.assertIsNone(iam.authenticate(self.store, "hash_u", "wrong"))
        # unknown usernames take the same verify path (timing equalised, no exception)
        self.assertIsNone(iam.authenticate(self.store, "ghost_user", "whatever"))

    def test_legacy_two_part_hash_verifies_and_upgrades_on_login(self):
        salt, digest = iam._hash("Old@2026", iterations=iam.LEGACY_PBKDF2_ITERATIONS)
        uid = self.store._exec(
            "INSERT INTO users (username, display_name, pass_hash, role, active, created_at, updated_at, "
            "tenant_id, scope) VALUES (?,?,?,?,1,?,?,?,?)",
            ("old_user", "Old", f"{salt}${digest}", "operator", appstore.now_str(), appstore.now_str(),
             self.tenant["id"], "customer"),
        )
        self.assertIsNotNone(iam.authenticate(self.store, "old_user", "Old@2026"))
        stored = self.store._q("SELECT pass_hash FROM users WHERE id = ?", (uid,))[0]["pass_hash"]
        self.assertTrue(stored.startswith(f"pbkdf2${iam.PBKDF2_ITERATIONS}$"))
        self.assertIsNotNone(iam.authenticate(self.store, "old_user", "Old@2026"))

    def test_password_change_and_reset_use_current_hash_format(self):
        u = self._user("changer", role="operator")
        iam.change_password(self.store, u["id"], "secret1", "NewPass@2026")
        stored = self.store._q("SELECT pass_hash FROM users WHERE id = ?", (u["id"],))[0]["pass_hash"]
        self.assertTrue(stored.startswith(f"pbkdf2${iam.PBKDF2_ITERATIONS}$"))
        self.assertIsNotNone(iam.authenticate(self.store, "changer", "NewPass@2026"))
        iam.reset_password(self.store, u["id"], "Reset@2026")
        self.assertIsNotNone(iam.authenticate(self.store, "changer", "Reset@2026"))


if __name__ == "__main__":
    unittest.main()
