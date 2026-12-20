"""SQLite-backed local store for assets, cache, templates, insights and rules."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  filename TEXT NOT NULL, stored_name TEXT NOT NULL, kind TEXT NOT NULL,
  md5 TEXT NOT NULL, size INTEGER NOT NULL, path TEXT NOT NULL,
  language TEXT DEFAULT '', tags TEXT DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS material_cache (
  account_id TEXT NOT NULL, md5 TEXT NOT NULL, kind TEXT NOT NULL,
  remote_id TEXT NOT NULL, thumb_url TEXT DEFAULT '', updated_at TEXT NOT NULL,
  PRIMARY KEY (account_id, md5, kind)
);
CREATE TABLE IF NOT EXISTS templates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE, config TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS insights (
  account_id TEXT NOT NULL, date TEXT NOT NULL, level TEXT NOT NULL,
  entity_id TEXT NOT NULL, entity_name TEXT DEFAULT '', parent_id TEXT DEFAULT '',
  spend REAL DEFAULT 0, impressions INTEGER DEFAULT 0, clicks INTEGER DEFAULT 0,
  conversions REAL DEFAULT 0, revenue REAL DEFAULT 0, currency TEXT DEFAULT 'USD',
  platform TEXT DEFAULT 'facebook',
  entity_created_at TEXT, updated_at TEXT NOT NULL,
  PRIMARY KEY (account_id, date, level, entity_id)
);
CREATE TABLE IF NOT EXISTS rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, config TEXT NOT NULL, enabled INTEGER DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rule_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rule_id INTEGER NOT NULL, at TEXT NOT NULL, target_level TEXT, target_id TEXT,
  target_name TEXT, metric TEXT, metric_value REAL, action TEXT, result TEXT,
  dry_run INTEGER DEFAULT 1, before_json TEXT, after_json TEXT, note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL, action TEXT NOT NULL, object_type TEXT DEFAULT '',
  object_id TEXT DEFAULT '', detail TEXT DEFAULT '',
  tenant_id INTEGER NOT NULL DEFAULT 0, actor TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS goals (
  account_id TEXT NOT NULL DEFAULT '', key TEXT NOT NULL,
  config TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY (account_id, key)
);
CREATE TABLE IF NOT EXISTS signal_configs (
  key TEXT NOT NULL PRIMARY KEY, config TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS safety_configs (
  key TEXT NOT NULL PRIMARY KEY, config TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL, name TEXT NOT NULL, config TEXT NOT NULL,
  owner TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_resources_kind ON resources(kind);
CREATE TABLE IF NOT EXISTS strategies (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE, config TEXT NOT NULL,
  owner TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quotas (
  scope TEXT NOT NULL PRIMARY KEY, config TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quota_usage (
  actor TEXT NOT NULL, period TEXT NOT NULL, created INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (actor, period)
);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL DEFAULT '',
  pass_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'viewer',
  active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL,
  created_at TEXT NOT NULL, last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tenants (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
  contact TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'active', plan TEXT NOT NULL DEFAULT 'custom',
  features TEXT NOT NULL DEFAULT '{}', expires_at TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS platform_settings (
  key TEXT NOT NULL PRIMARY KEY, config TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id INTEGER NOT NULL DEFAULT 0,
  kind TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL,
  body TEXT NOT NULL DEFAULT '',
  link TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  read_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_notifications_tenant ON notifications(tenant_id, id);
CREATE TABLE IF NOT EXISTS dramas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  short_name TEXT NOT NULL DEFAULT '',
  package_name TEXT NOT NULL DEFAULT '',
  landing_page TEXT NOT NULL DEFAULT '',
  target_cpa REAL NOT NULL DEFAULT 0,
  target_roas REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'active',
  note TEXT NOT NULL DEFAULT '',
  tenant_id INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dramas_tenant ON dramas(tenant_id);
CREATE TABLE IF NOT EXISTS report_schedules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  group_by TEXT NOT NULL DEFAULT 'date',
  days INTEGER NOT NULL DEFAULT 7,
  platform TEXT NOT NULL DEFAULT '',
  cadence_minutes INTEGER NOT NULL DEFAULT 1440,
  enabled INTEGER NOT NULL DEFAULT 1,
  last_run_at TEXT NOT NULL DEFAULT '',
  tenant_id INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_report_schedules_tenant ON report_schedules(tenant_id);
"""


class LocalStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._audit_ctx = threading.local()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._migrate()

    def _migrate(self) -> None:
        """Additive migrations for existing local databases (safe to re-run)."""
        cols = {row[1] for row in self._conn.execute("PRAGMA table_info(insights)").fetchall()}
        if "platform" not in cols:
            self._conn.execute("ALTER TABLE insights ADD COLUMN platform TEXT DEFAULT 'facebook'")
            self._conn.commit()
        insight_cols = {row[1] for row in self._conn.execute("PRAGMA table_info(insights)").fetchall()}
        for col, decl in (("reach", "INTEGER DEFAULT 0"), ("frequency", "REAL DEFAULT 0"),
                          ("cpm", "REAL DEFAULT 0")):
            if col not in insight_cols:
                self._conn.execute(f"ALTER TABLE insights ADD COLUMN {col} {decl}")
        # 数据归属列（本地多用户），老库平滑升级，默认空=兼容历史数据
        for table in ("rules", "templates", "resources", "strategies"):
            existing = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if "owner" not in existing:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN owner TEXT NOT NULL DEFAULT ''")
        # 多租户：users 归属客户 / 平台方 + 可逆密码副本；业务表按 tenant_id 隔离
        user_cols = {r[1] for r in self._conn.execute("PRAGMA table_info(users)").fetchall()}
        for col, decl in (("tenant_id", "INTEGER NOT NULL DEFAULT 0"),
                          ("scope", "TEXT NOT NULL DEFAULT 'customer'"),
                          ("password_enc", "TEXT NOT NULL DEFAULT ''"),
                          ("feature_scope", "TEXT NOT NULL DEFAULT ''")):
            if col not in user_cols:
                self._conn.execute(f"ALTER TABLE users ADD COLUMN {col} {decl}")
        for table in ("rules", "templates", "resources", "strategies", "assets"):
            existing = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})").fetchall()}
            if "tenant_id" not in existing:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN tenant_id INTEGER NOT NULL DEFAULT 0")
        # 审计日志按客户维度归档：tenant_id（0=平台级 / 未归属）+ actor（操作人）
        audit_cols = {r[1] for r in self._conn.execute("PRAGMA table_info(audit)").fetchall()}
        added_tenant_col = "tenant_id" not in audit_cols
        added_actor_col = "actor" not in audit_cols
        if added_tenant_col:
            self._conn.execute("ALTER TABLE audit ADD COLUMN tenant_id INTEGER NOT NULL DEFAULT 0")
        if added_actor_col:
            self._conn.execute("ALTER TABLE audit ADD COLUMN actor TEXT NOT NULL DEFAULT ''")
        self._conn.commit()
        if added_tenant_col or added_actor_col:
            self._backfill_audit_scope(added_tenant_col, added_actor_col)

    def _backfill_audit_scope(self, fill_tenant: bool, fill_actor: bool) -> None:
        """One-off best-effort attribution of legacy audit rows to a customer/actor."""
        rows = self._conn.execute(
            "SELECT id, action, object_type, object_id, detail, tenant_id, actor FROM audit").fetchall()
        actors = [r[0] for r in self._conn.execute(
            "SELECT username FROM users WHERE scope = 'platform' AND role = 'super_admin' AND active = 1").fetchall()]
        default_actor = str(actors[0]) if len(actors) == 1 else ""
        users = {str(r[0]): int(r[1] or 0) for r in self._conn.execute(
            "SELECT id, tenant_id FROM users").fetchall()}
        for r in rows:
            rid, action, otype, oid, detail = r[0], r[1], r[2] or "", str(r[3] or ""), r[4] or ""
            tid, actor = int(r[5] or 0), r[6] or ""
            try:
                d = json.loads(detail) if detail else {}
            except (TypeError, ValueError):
                d = {}
            if not isinstance(d, dict):
                d = {}
            if fill_tenant and not tid:
                raw = d.get("tenant_id")
                if isinstance(raw, int) or (isinstance(raw, str) and raw.isdigit()):
                    tid = int(raw)
                if not tid and otype == "tenant" and oid.isdigit():
                    tid = int(oid)
                if not tid and otype == "user" and oid.isdigit():
                    tid = users.get(oid, 0)
            if fill_actor and not actor:
                actor = str(d.get("by") or d.get("actor") or "")
                if not actor and action in (
                        "tenant_create", "tenant_update", "tenant_delete", "tenant_account_assign",
                        "user_create", "user_update", "user_delete", "user_reset_password",
                        "platform_password_reveal", "platform_settings_save", "platform_settings_reset"):
                    actor = default_actor
            if tid != int(r[5] or 0) or actor != (r[6] or ""):
                self._conn.execute("UPDATE audit SET tenant_id = ?, actor = ? WHERE id = ?", (tid, actor, rid))
        self._conn.commit()

    def set_audit_context(self, *, actor: str = "", tenant_id: int = 0) -> None:
        """Per-request attribution for audit rows (thread-local; set by the HTTP layer)."""
        self._audit_ctx.actor = str(actor or "")
        try:
            self._audit_ctx.tenant_id = int(tenant_id or 0)
        except (TypeError, ValueError):
            self._audit_ctx.tenant_id = 0

    def _q(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def _exec(self, sql: str, params: tuple = ()) -> int:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur.lastrowid

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---- assets ---------------------------------------------------
    def add_asset(self, *, kind: str, filename: str, stored_name: str, md5: str,
                  size: int, path: str, language: str = "", tags: str = "",
                  tenant_id: int = 0) -> dict:
        aid = self._exec(
            "INSERT INTO assets (filename, stored_name, kind, md5, size, path, language, tags, created_at, tenant_id) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (filename, stored_name, kind, md5, size, path, language, tags, now_str(), int(tenant_id or 0)),
        )
        return self.get_asset(aid) or {}

    def list_assets(self, tenant_id: int | None = None) -> list[dict]:
        if tenant_id is None:
            return self._q("SELECT * FROM assets ORDER BY id DESC")
        return self._q("SELECT * FROM assets WHERE tenant_id = ? ORDER BY id DESC", (int(tenant_id),))

    def get_asset(self, asset_id: int) -> dict | None:
        rows = self._q("SELECT * FROM assets WHERE id = ?", (asset_id,))
        return rows[0] if rows else None

    def delete_asset(self, asset_id: int) -> None:
        self._exec("DELETE FROM assets WHERE id = ?", (asset_id,))

    def update_asset(self, asset_id: int, *, language: str | None = None, tags: str | None = None) -> None:
        fields, params = [], []
        if language is not None:
            fields.append("language = ?"); params.append(language)
        if tags is not None:
            fields.append("tags = ?"); params.append(tags)
        if fields:
            params.append(asset_id)
            self._exec(f"UPDATE assets SET {', '.join(fields)} WHERE id = ?", tuple(params))

    # ---- material cache -------------------------------------------
    def cache_get(self, account_id: str, md5: str, kind: str) -> dict | None:
        rows = self._q(
            "SELECT * FROM material_cache WHERE account_id = ? AND md5 = ? AND kind = ?",
            (account_id, md5, kind),
        )
        return rows[0] if rows else None

    def cache_put(self, account_id: str, md5: str, kind: str, remote_id: str, thumb_url: str = "") -> None:
        self._exec(
            "INSERT INTO material_cache (account_id, md5, kind, remote_id, thumb_url, updated_at) "
            "VALUES (?,?,?,?,?,?) ON CONFLICT(account_id, md5, kind) DO UPDATE SET "
            "remote_id = excluded.remote_id, thumb_url = excluded.thumb_url, updated_at = excluded.updated_at",
            (account_id, md5, kind, remote_id, thumb_url, now_str()),
        )

    # ---- templates ------------------------------------------------
    @staticmethod
    def _scoped_name(name: str, tenant_id: int) -> str:
        return f"t{int(tenant_id)}::{name}" if int(tenant_id or 0) > 0 else str(name)

    @staticmethod
    def _unscoped_name(name: str, tenant_id: int) -> str:
        prefix = f"t{int(tenant_id)}::" if int(tenant_id or 0) > 0 else ""
        if prefix and str(name).startswith(prefix):
            return str(name)[len(prefix):]
        return str(name)

    def save_template(self, name: str, config: dict, tenant_id: int = 0) -> dict:
        ts = now_str()
        tid = int(tenant_id or 0)
        key = self._scoped_name(name, tid)
        self._exec(
            "INSERT INTO templates (name, config, created_at, updated_at, tenant_id) VALUES (?,?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET config = excluded.config, updated_at = excluded.updated_at",
            (key, json.dumps(config, ensure_ascii=False), ts, ts, tid),
        )
        return next(t for t in self.list_templates(tenant_id=tid) if t["name"] == name)

    def list_templates(self, tenant_id: int | None = None) -> list[dict]:
        if tenant_id is None:
            rows = self._q("SELECT * FROM templates ORDER BY updated_at DESC, id DESC")
        else:
            rows = self._q("SELECT * FROM templates WHERE tenant_id = ? ORDER BY updated_at DESC, id DESC",
                           (int(tenant_id),))
        for row in rows:
            try:
                row["config"] = json.loads(row["config"])
            except (TypeError, json.JSONDecodeError):
                row["config"] = {}
            row["name"] = self._unscoped_name(row.get("name") or "", int(row.get("tenant_id") or 0))
        return rows

    def get_template(self, template_id: int) -> dict | None:
        return next((t for t in self.list_templates() if t["id"] == template_id), None)

    def delete_template(self, template_id: int) -> None:
        self._exec("DELETE FROM templates WHERE id = ?", (template_id,))

    # ---- insights -------------------------------------------------
    def upsert_insight(self, row: dict) -> None:
        self._exec(
            "INSERT INTO insights (account_id, date, level, entity_id, entity_name, parent_id, spend, "
            "impressions, clicks, conversions, revenue, currency, platform, entity_created_at, updated_at, "
            "reach, frequency, cpm) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(account_id, date, level, entity_id) DO UPDATE SET "
            "entity_name=excluded.entity_name, parent_id=excluded.parent_id, spend=excluded.spend, "
            "impressions=excluded.impressions, clicks=excluded.clicks, conversions=excluded.conversions, "
            "revenue=excluded.revenue, currency=excluded.currency, platform=excluded.platform, "
            "entity_created_at=excluded.entity_created_at, updated_at=excluded.updated_at, "
            "reach=excluded.reach, frequency=excluded.frequency, cpm=excluded.cpm",
            (
                row["account_id"], row["date"], row.get("level", "campaign"), str(row["entity_id"]),
                row.get("entity_name", ""), row.get("parent_id", ""), float(row.get("spend") or 0),
                int(row.get("impressions") or 0), int(row.get("clicks") or 0),
                float(row.get("conversions") or 0), float(row.get("revenue") or 0),
                row.get("currency", "USD"), row.get("platform") or "facebook",
                row.get("entity_created_at"), now_str(),
                int(row.get("reach") or 0), float(row.get("frequency") or 0),
                float(row.get("cpm") or 0),
            ),
        )

    def insights(self, *, account_id: str | None = None, since: str | None = None,
                 until: str | None = None, level: str | None = None,
                 platform: str | None = None) -> list[dict]:
        sql = "SELECT * FROM insights WHERE 1=1"
        params: list[Any] = []
        if account_id:
            sql += " AND account_id = ?"; params.append(account_id)
        if since:
            sql += " AND date >= ?"; params.append(since)
        if until:
            sql += " AND date <= ?"; params.append(until)
        if level:
            sql += " AND level = ?"; params.append(level)
        if platform:
            sql += " AND COALESCE(NULLIF(platform, ''), 'facebook') = ?"; params.append(platform)
        sql += " ORDER BY date, entity_id"
        return self._q(sql, tuple(params))

    def clear_insights(self, account_id: str | None = None) -> None:
        if account_id:
            self._exec("DELETE FROM insights WHERE account_id = ?", (account_id,))
        else:
            self._exec("DELETE FROM insights")

    # ---- rules ----------------------------------------------------
    def add_rule(self, name: str, config: dict, enabled: bool = True, tenant_id: int = 0) -> dict:
        rid = self._exec(
            "INSERT INTO rules (name, config, enabled, created_at, updated_at, tenant_id) VALUES (?,?,?,?,?,?)",
            (name, json.dumps(config, ensure_ascii=False), 1 if enabled else 0, now_str(), now_str(),
             int(tenant_id or 0)),
        )
        return self.get_rule(rid) or {}

    def get_rule(self, rule_id: int) -> dict | None:
        return next((r for r in self.list_rules() if r["id"] == rule_id), None)

    def list_rules(self, tenant_id: int | None = None) -> list[dict]:
        if tenant_id is None:
            rows = self._q("SELECT * FROM rules ORDER BY id DESC")
        else:
            rows = self._q("SELECT * FROM rules WHERE tenant_id = ? ORDER BY id DESC", (int(tenant_id),))
        for row in rows:
            try:
                row["config"] = json.loads(row["config"])
            except (TypeError, json.JSONDecodeError):
                row["config"] = {}
            row["enabled"] = bool(row["enabled"])
        return rows

    def set_rule_enabled(self, rule_id: int, enabled: bool) -> None:
        self._exec("UPDATE rules SET enabled = ?, updated_at = ? WHERE id = ?",
                   (1 if enabled else 0, now_str(), rule_id))

    def delete_rule(self, rule_id: int) -> None:
        self._exec("DELETE FROM rules WHERE id = ?", (rule_id,))
        self._exec("DELETE FROM rule_runs WHERE rule_id = ?", (rule_id,))

    def add_rule_run(self, **kw: Any) -> int:
        return self._exec(
            "INSERT INTO rule_runs (rule_id, at, target_level, target_id, target_name, metric, metric_value, "
            "action, result, dry_run, before_json, after_json, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                kw["rule_id"], kw.get("at") or now_str(), kw.get("target_level", ""), str(kw.get("target_id", "")),
                kw.get("target_name", ""), kw.get("metric", ""), kw.get("metric_value"),
                kw.get("action", ""), kw.get("result", ""), 1 if kw.get("dry_run", True) else 0,
                json.dumps(kw.get("before") or {}, ensure_ascii=False),
                json.dumps(kw.get("after") or {}, ensure_ascii=False), kw.get("note", ""),
            ),
        )

    def list_rule_runs(self, rule_id: int | None = None, limit: int = 100) -> list[dict]:
        if rule_id is None:
            rows = self._q("SELECT * FROM rule_runs ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self._q("SELECT * FROM rule_runs WHERE rule_id = ? ORDER BY id DESC LIMIT ?",
                           (rule_id, limit))
        for row in rows:
            row["dry_run"] = bool(row["dry_run"])
            for key in ("before_json", "after_json"):
                try:
                    row[key] = json.loads(row[key] or "{}")
                except json.JSONDecodeError:
                    row[key] = {}
        return rows

    def get_rule_run(self, run_id: int) -> dict | None:
        return next((r for r in self.list_rule_runs(limit=10000) if r["id"] == run_id), None)

    def count_rule_actions_today(self, rule_id: int, day_prefix: str) -> int:
        rows = self._q(
            "SELECT COUNT(*) AS n FROM rule_runs WHERE rule_id = ? AND at LIKE ? AND result != 'skipped'",
            (rule_id, day_prefix + "%"),
        )
        return int(rows[0]["n"]) if rows else 0

    def last_target_action_at(self, rule_id: int, target_id: str) -> str | None:
        rows = self._q(
            "SELECT at FROM rule_runs WHERE rule_id = ? AND target_id = ? AND result != 'skipped' "
            "ORDER BY id DESC LIMIT 1",
            (rule_id, str(target_id)),
        )
        return rows[0]["at"] if rows else None

    # ---- goals / 投放目标 -----------------------------------------
    def save_goal(self, account_id: str, config: dict, key: str = "default") -> dict:
        self._exec(
            "INSERT INTO goals (account_id, key, config, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(account_id, key) DO UPDATE SET config=excluded.config, updated_at=excluded.updated_at",
            (str(account_id or ""), str(key or "default"),
             json.dumps(config, ensure_ascii=False), now_str()),
        )
        return self.get_goal(account_id, key) or {}

    def get_goal(self, account_id: str, key: str = "default") -> dict | None:
        rows = self._q("SELECT * FROM goals WHERE account_id = ? AND key = ?",
                       (str(account_id or ""), str(key or "default")))
        if not rows:
            return None
        row = rows[0]
        try:
            row["config"] = json.loads(row["config"])
        except (TypeError, json.JSONDecodeError):
            row["config"] = {}
        return row

    def list_goals(self) -> list[dict]:
        rows = self._q("SELECT * FROM goals ORDER BY account_id, key")
        for row in rows:
            try:
                row["config"] = json.loads(row["config"])
            except (TypeError, json.JSONDecodeError):
                row["config"] = {}
        return rows

    def delete_goal(self, account_id: str, key: str = "default") -> None:
        self._exec("DELETE FROM goals WHERE account_id = ? AND key = ?",
                   (str(account_id or ""), str(key or "default")))

    # ---- signal configs (CAPI checklist only, no PII) -------------
    def save_signal_config(self, key: str, config: dict) -> dict:
        key = str(key or "capi")
        self._exec(
            "INSERT INTO signal_configs (key, config, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET config=excluded.config, updated_at=excluded.updated_at",
            (key, json.dumps(config, ensure_ascii=False), now_str()),
        )
        return self.get_signal_config(key) or {}

    def get_signal_config(self, key: str = "capi") -> dict | None:
        rows = self._q("SELECT * FROM signal_configs WHERE key = ?", (str(key or "capi"),))
        if not rows:
            return None
        row = rows[0]
        try:
            row["config"] = json.loads(row["config"])
        except (TypeError, json.JSONDecodeError):
            row["config"] = {}
        return row

    def delete_signal_config(self, key: str = "capi") -> None:
        self._exec("DELETE FROM signal_configs WHERE key = ?", (str(key or "capi"),))

    # ---- safety guardrails (kill switch config only) --------------
    def save_safety_config(self, key: str, config: dict) -> dict:
        key = str(key or "default")
        self._exec(
            "INSERT INTO safety_configs (key, config, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET config=excluded.config, updated_at=excluded.updated_at",
            (key, json.dumps(config, ensure_ascii=False), now_str()),
        )
        return self.get_safety_config(key) or {}

    def get_safety_config(self, key: str = "default") -> dict | None:
        rows = self._q("SELECT * FROM safety_configs WHERE key = ?", (str(key or "default"),))
        if not rows:
            return None
        row = rows[0]
        try:
            row["config"] = json.loads(row["config"])
        except (TypeError, json.JSONDecodeError):
            row["config"] = {}
        return row

    def list_safety_configs(self) -> list[dict]:
        rows = self._q("SELECT * FROM safety_configs ORDER BY key")
        for row in rows:
            try:
                row["config"] = json.loads(row["config"])
            except (TypeError, json.JSONDecodeError):
                row["config"] = {}
        return rows

    def delete_safety_config(self, key: str = "default") -> None:
        self._exec("DELETE FROM safety_configs WHERE key = ?", (str(key or "default"),))

    # ---- resources (reusable pools) -------------------------------
    def add_resource(self, *, kind: str, name: str, config: dict, owner: str = "",
                     tenant_id: int = 0) -> dict:
        rid = self._exec(
            "INSERT INTO resources (kind, name, config, owner, created_at, updated_at, tenant_id) "
            "VALUES (?,?,?,?,?,?,?)",
            (str(kind), str(name), json.dumps(config, ensure_ascii=False), str(owner or ""),
             now_str(), now_str(), int(tenant_id or 0)),
        )
        return self.get_resource(rid) or {}

    def get_resource(self, resource_id: int) -> dict | None:
        rows = self._q("SELECT * FROM resources WHERE id = ?", (resource_id,))
        return self._decode_resource(rows[0]) if rows else None

    def list_resources(self, *, kind: str | None = None, owner: str | None = None,
                       tenant_id: int | None = None) -> list[dict]:
        sql, params = "SELECT * FROM resources WHERE 1=1", []
        if kind:
            sql += " AND kind = ?"; params.append(str(kind))
        if owner is not None:
            sql += " AND (owner = ? OR owner = '')"; params.append(str(owner))
        if tenant_id is not None:
            sql += " AND tenant_id = ?"; params.append(int(tenant_id))
        sql += " ORDER BY kind, id DESC"
        return [self._decode_resource(r) for r in self._q(sql, tuple(params))]

    def update_resource(self, resource_id: int, *, name: str | None = None,
                        config: dict | None = None) -> None:
        fields, params = [], []
        if name is not None:
            fields.append("name = ?"); params.append(str(name))
        if config is not None:
            fields.append("config = ?"); params.append(json.dumps(config, ensure_ascii=False))
        if fields:
            fields.append("updated_at = ?"); params.append(now_str())
            params.append(resource_id)
            self._exec(f"UPDATE resources SET {', '.join(fields)} WHERE id = ?", tuple(params))

    def delete_resource(self, resource_id: int) -> None:
        self._exec("DELETE FROM resources WHERE id = ?", (resource_id,))

    @staticmethod
    def _decode_resource(row: dict) -> dict:
        row = dict(row)
        try:
            row["config"] = json.loads(row.get("config") or "{}")
        except json.JSONDecodeError:
            row["config"] = {}
        return row

    # ---- strategies (reusable six-section configs) ----------------
    def save_strategy(self, name: str, config: dict, owner: str = "", tenant_id: int = 0) -> dict:
        ts = now_str()
        tid = int(tenant_id or 0)
        key = self._scoped_name(name, tid)
        self._exec(
            "INSERT INTO strategies (name, config, owner, created_at, updated_at, tenant_id) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET config=excluded.config, owner=excluded.owner, updated_at=excluded.updated_at",
            (key, json.dumps(config, ensure_ascii=False), str(owner or ""), ts, ts, tid),
        )
        return next(s for s in self.list_strategies(tenant_id=tid) if s["name"] == name)

    def list_strategies(self, *, owner: str | None = None, tenant_id: int | None = None) -> list[dict]:
        sql, params = "SELECT * FROM strategies WHERE 1=1", []
        if owner is not None:
            sql += " AND (owner = ? OR owner = '')"; params.append(str(owner))
        if tenant_id is not None:
            sql += " AND tenant_id = ?"; params.append(int(tenant_id))
        sql += " ORDER BY updated_at DESC, id DESC"
        rows = self._q(sql, tuple(params))
        for row in rows:
            try:
                row["config"] = json.loads(row["config"])
            except json.JSONDecodeError:
                row["config"] = {}
            row["name"] = self._unscoped_name(row.get("name") or "", int(row.get("tenant_id") or 0))
        return rows

    def delete_strategy(self, strategy_id: int) -> None:
        self._exec("DELETE FROM strategies WHERE id = ?", (strategy_id,))

    # ---- quotas (count dimension; overlaps safety.py amount caps) -
    def save_quota(self, scope: str, config: dict) -> dict:
        self._exec(
            "INSERT INTO quotas (scope, config, updated_at) VALUES (?,?,?) "
            "ON CONFLICT(scope) DO UPDATE SET config=excluded.config, updated_at=excluded.updated_at",
            (str(scope), json.dumps(config, ensure_ascii=False), now_str()),
        )
        return self.get_quota(scope) or {}

    def get_quota(self, scope: str = "default") -> dict | None:
        rows = self._q("SELECT * FROM quotas WHERE scope = ?", (str(scope),))
        if not rows:
            return None
        row = rows[0]
        try:
            row["config"] = json.loads(row["config"])
        except json.JSONDecodeError:
            row["config"] = {}
        return row

    def list_quotas(self) -> list[dict]:
        rows = self._q("SELECT * FROM quotas ORDER BY scope")
        for row in rows:
            try:
                row["config"] = json.loads(row["config"])
            except json.JSONDecodeError:
                row["config"] = {}
        return rows

    def delete_quota(self, scope: str) -> None:
        self._exec("DELETE FROM quotas WHERE scope = ?", (str(scope),))

    def bump_quota_usage(self, actor: str, period: str, amount: int = 1) -> None:
        self._exec(
            "INSERT INTO quota_usage (actor, period, created) VALUES (?,?,?) "
            "ON CONFLICT(actor, period) DO UPDATE SET created = created + excluded.created",
            (str(actor), str(period), int(amount)),
        )

    def quota_usage(self, actor: str, period: str) -> int:
        rows = self._q("SELECT created FROM quota_usage WHERE actor = ? AND period = ?",
                       (str(actor), str(period)))
        return int(rows[0]["created"]) if rows else 0

    # ---- audit ----------------------------------------------------
    def audit(self, action: str, object_type: str = "", object_id: str = "", detail: Any = "",
              *, tenant_id: int | None = None, actor: str | None = None) -> None:
        if not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False)
        try:
            parsed = json.loads(detail) if detail else {}
        except (TypeError, ValueError):
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        ctx = getattr(self, "_audit_ctx", None)
        tid = tenant_id
        if tid is None:
            tid = 0
            raw = parsed.get("tenant_id")
            if isinstance(raw, int) or (isinstance(raw, str) and raw.isdigit()):
                tid = int(raw)
            if not tid and object_type == "tenant" and str(object_id).isdigit():
                tid = int(object_id)
            if not tid and object_type == "user" and str(object_id).isdigit():
                found = self._q("SELECT tenant_id FROM users WHERE id = ?", (int(object_id),))
                if found:
                    tid = int(found[0].get("tenant_id") or 0)
            if not tid:
                tid = int(getattr(ctx, "tenant_id", 0) or 0)
        if actor is None:
            actor = str(parsed.get("by") or parsed.get("actor") or "")
            if not actor:
                actor = str(getattr(ctx, "actor", "") or "")
        self._exec(
            "INSERT INTO audit (at, action, object_type, object_id, detail, tenant_id, actor) "
            "VALUES (?,?,?,?,?,?,?)",
            (now_str(), action, object_type, str(object_id), detail, int(tid or 0), str(actor or "")),
        )

    def list_audit(self, limit: int = 100, tenant_id: int | None = None) -> list[dict]:
        if tenant_id is None:
            return self._q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        return self._q("SELECT * FROM audit WHERE tenant_id = ? ORDER BY id DESC LIMIT ?",
                       (int(tenant_id), limit))

    def audit_tenant_counts(self) -> list[dict]:
        """Per-customer audit totals (plus tenant 0 = platform-level / unattributed)."""
        return self._q("SELECT tenant_id, COUNT(*) AS n FROM audit GROUP BY tenant_id")

    # ---- notification center (站内通知：全部 / 未读 / 已读) -----------
    _NOTIFICATION_KEEP = 200

    def add_notification(self, *, tenant_id: int = 0, kind: str = "", title: str = "",
                         body: str = "", link: str = "") -> int:
        """Record an in-app notification for a tenant bucket (0 = platform-level)."""
        tid = int(tenant_id or 0)
        title = str(title or "").strip()[:200]
        if not title:
            return 0
        nid = self._exec(
            "INSERT INTO notifications (tenant_id, kind, title, body, link, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (tid, str(kind or "")[:40], title, str(body or "")[:500], str(link or "")[:200], now_str()),
        )
        # Bound the table: keep only the newest N per tenant bucket.
        self._exec(
            "DELETE FROM notifications WHERE tenant_id = ? AND id NOT IN "
            "(SELECT id FROM notifications WHERE tenant_id = ? ORDER BY id DESC LIMIT ?)",
            (tid, tid, self._NOTIFICATION_KEEP),
        )
        return nid

    def list_notifications(self, tenant_id: int = 0, *, limit: int = 30,
                           status: str = "all") -> list[dict]:
        tid = int(tenant_id or 0)
        lim = max(1, min(100, int(limit or 30)))
        where = "tenant_id = ?"
        if status == "unread":
            where += " AND read_at = ''"
        elif status == "read":
            where += " AND read_at != ''"
        return self._q(
            f"SELECT * FROM notifications WHERE {where} ORDER BY id DESC LIMIT ?",
            (tid, lim),
        )

    def unread_notification_count(self, tenant_id: int = 0) -> int:
        rows = self._q(
            "SELECT COUNT(*) AS n FROM notifications WHERE tenant_id = ? AND read_at = ''",
            (int(tenant_id or 0),),
        )
        return int(rows[0]["n"]) if rows else 0

    def mark_notifications_read(self, tenant_id: int = 0, ids: list[int] | None = None) -> int:
        """Mark ``ids`` (or every unread row when ``ids`` is None) as read; returns rows changed."""
        tid = int(tenant_id or 0)
        stamp = now_str()
        with self._lock:
            if ids is None:
                cur = self._conn.execute(
                    "UPDATE notifications SET read_at = ? WHERE tenant_id = ? AND read_at = ''",
                    (stamp, tid),
                )
            else:
                clean = [int(i) for i in ids if isinstance(i, int) or str(i).isdigit()]
                if not clean:
                    return 0
                marks = ",".join("?" for _ in clean)
                cur = self._conn.execute(
                    f"UPDATE notifications SET read_at = ? WHERE tenant_id = ? AND read_at = '' AND id IN ({marks})",
                    (stamp, tid, *clean),
                )
            self._conn.commit()
            return int(cur.rowcount or 0)

    # ---- dramas (短剧剧目档案：投放的数据主轴) -------------------------
    DRAMA_STATUSES = ("active", "paused", "archived")

    def list_dramas(self, tenant_id: int | None = None) -> list[dict]:
        if tenant_id is None:
            return self._q("SELECT * FROM dramas ORDER BY id DESC")
        return self._q("SELECT * FROM dramas WHERE tenant_id = ? ORDER BY id DESC", (int(tenant_id),))

    def get_drama(self, drama_id: int) -> dict | None:
        rows = self._q("SELECT * FROM dramas WHERE id = ?", (int(drama_id),))
        return rows[0] if rows else None

    def add_drama(self, *, name: str, short_name: str = "", package_name: str = "",
                  landing_page: str = "", target_cpa: float = 0, target_roas: float = 0,
                  status: str = "active", note: str = "", tenant_id: int = 0) -> dict:
        did = self._exec(
            "INSERT INTO dramas (name, short_name, package_name, landing_page, target_cpa, "
            "target_roas, status, note, tenant_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (str(name), str(short_name or ""), str(package_name or ""), str(landing_page or ""),
             float(target_cpa or 0), float(target_roas or 0), str(status or "active"),
             str(note or ""), int(tenant_id or 0), now_str(), now_str()),
        )
        return self.get_drama(did) or {}

    def update_drama(self, drama_id: int, **fields: Any) -> dict:
        allowed = ("name", "short_name", "package_name", "landing_page", "target_cpa",
                   "target_roas", "status", "note")
        sets, params = [], []
        for key in allowed:
            if fields.get(key) is not None:
                sets.append(f"{key} = ?")
                params.append(fields[key])
        if sets:
            sets.append("updated_at = ?")
            params.append(now_str())
            params.append(int(drama_id))
            self._exec(f"UPDATE dramas SET {', '.join(sets)} WHERE id = ?", tuple(params))
        return self.get_drama(drama_id) or {}

    def delete_drama(self, drama_id: int) -> None:
        self._exec("DELETE FROM dramas WHERE id = ?", (int(drama_id),))

    # ---- scheduled report snapshots (定时报表) -------------------------
    REPORT_SCHEDULE_CADENCES = (30, 60, 180, 360, 720, 1440)
    REPORT_SCHEDULE_GROUP_BY = ("date", "campaign", "account", "project", "optimizer", "department")

    def list_report_schedules(self, tenant_id: int | None = None) -> list[dict]:
        if tenant_id is None:
            return self._q("SELECT * FROM report_schedules ORDER BY id DESC")
        return self._q("SELECT * FROM report_schedules WHERE tenant_id = ? ORDER BY id DESC",
                       (int(tenant_id),))

    def get_report_schedule(self, schedule_id: int) -> dict | None:
        rows = self._q("SELECT * FROM report_schedules WHERE id = ?", (int(schedule_id),))
        return rows[0] if rows else None

    def add_report_schedule(self, *, name: str, group_by: str = "date", days: int = 7,
                            platform: str = "", cadence_minutes: int = 1440,
                            enabled: bool = True, tenant_id: int = 0) -> dict:
        sid = self._exec(
            "INSERT INTO report_schedules (name, group_by, days, platform, cadence_minutes, "
            "enabled, last_run_at, tenant_id, created_at, updated_at) VALUES (?,?,?,?,?,?,'',?,?,?)",
            (str(name), str(group_by or "date"), int(days or 7), str(platform or ""),
             int(cadence_minutes or 1440), 1 if enabled else 0, int(tenant_id or 0),
             now_str(), now_str()),
        )
        return self.get_report_schedule(sid) or {}

    def update_report_schedule(self, schedule_id: int, **fields: Any) -> dict:
        if "enabled" in fields and fields["enabled"] is not None:
            fields["enabled"] = 1 if fields["enabled"] else 0
        allowed = ("name", "group_by", "days", "platform", "cadence_minutes", "enabled")
        sets, params = [], []
        for key in allowed:
            value = fields.get(key)
            if value is not None:
                sets.append(f"{key} = ?")
                params.append(value)
        if sets:
            sets.append("updated_at = ?")
            params.append(now_str())
            params.append(int(schedule_id))
            self._exec(f"UPDATE report_schedules SET {', '.join(sets)} WHERE id = ?", tuple(params))
        return self.get_report_schedule(schedule_id) or {}

    def touch_report_schedule_run(self, schedule_id: int, when: str) -> None:
        self._exec("UPDATE report_schedules SET last_run_at = ? WHERE id = ?",
                   (str(when), int(schedule_id)))

    def delete_report_schedule(self, schedule_id: int) -> None:
        self._exec("DELETE FROM report_schedules WHERE id = ?", (int(schedule_id),))

    # ---- platform-level business settings (super admin defaults) ------
    def get_platform_settings(self) -> dict[str, Any]:
        rows = self._q("SELECT config FROM platform_settings WHERE key = 'default'")
        if not rows:
            return {}
        try:
            data = json.loads(rows[0].get("config") or "{}")
        except (TypeError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def save_platform_settings(self, config: dict[str, Any]) -> None:
        self._exec(
            "INSERT OR REPLACE INTO platform_settings (key, config, updated_at) VALUES ('default', ?, ?)",
            (json.dumps(config, ensure_ascii=False), now_str()),
        )
