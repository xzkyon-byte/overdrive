"""Identity, tenants and role-based access control.

Two account universes share the `users` table:

* ``scope='customer'`` – users of a paying customer (tenant).  Roles:
  viewer / analyst / operator / admin.  They only see their tenant's data and
  only the channels/strategies the platform operator enabled for that tenant
  (enforced in webui.py via tenancy.py).  All accounts of one tenant form a
  single user group sharing that tenant's data; the tenant admin (created by
  the platform team) may create sub-users and narrow each sub-user's visible
  channels / strategies (``users.feature_scope``), never beyond the tenant's
  own entitlements.
* ``scope='platform'`` – the vendor's own team.  Roles:
  super_admin (developer/owner: everything incl. customer password reveal) and
  platform_op (colleague: create customers, grant entitlements, reset customer
  passwords, view the platform dashboard; cannot reveal plaintext or manage the
  platform team).

Passwords are verified with salted PBKDF2 hashes.  Because the product owner
explicitly needs a super-admin-only "show password" feature, a second copy is
kept reversibly encrypted with ``secretbox`` (server key outside the DB); every
reveal is written to the audit log.  Customer-facing roles never see it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import secretbox
from .appstore import LocalStore, now_str

ROLES = {
    "viewer": {"label": "访客", "rank": 0,
               "perms": ["view.overview", "view.reports", "view.assets"]},
    "analyst": {"label": "分析师", "rank": 1,
                "perms": ["view.overview", "view.reports", "view.assets", "view.rules",
                          "export.reports", "view.targets"]},
    "operator": {"label": "投手", "rank": 2,
                 "perms": ["view.overview", "view.reports", "view.assets", "view.rules",
                           "export.reports", "view.targets", "create.job", "create.rule",
                           "manage.resources", "run.dry", "request.live"]},
    "admin": {"label": "管理员", "rank": 3,
              "perms": ["view.overview", "view.reports", "view.assets", "view.rules",
                        "export.reports", "view.targets", "create.job", "create.rule",
                        "manage.resources", "run.dry", "request.live", "manage.users",
                        "manage.guardrails"]},
}

PLATFORM_ROLES = {
    "super_admin": {"label": "超级管理员", "rank": 9,
                    "perms": ["*"]},
    "platform_op": {"label": "平台运营", "rank": 5,
                    "perms": ["manage.tenants", "view.platform.data", "reset.password",
                              "change.own.password"]},
}

_ROLE_PERMS = {role: set(cfg["perms"]) for role, cfg in ROLES.items()}
_PLATFORM_PERMS = {role: set(cfg["perms"]) for role, cfg in PLATFORM_ROLES.items()}

customer_scope = "customer"
platform_scope = "platform"


PBKDF2_ITERATIONS = 600_000
LEGACY_PBKDF2_ITERATIONS = 120_000
HASH_SCHEME = "pbkdf2"

# Sessions expire after this much inactivity.  Platform staff (who can reach
# customer accounts) get a shorter window than customers.
SESSION_IDLE_SECONDS = 7 * 24 * 3600
PLATFORM_SESSION_IDLE_SECONDS = 24 * 3600
_SESSION_RETENTION_SECONDS = 30 * 24 * 3600


def _hash(password: str, salt: bytes | None = None,
          iterations: int = PBKDF2_ITERATIONS) -> tuple[str, str]:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
    return salt.hex(), digest.hex()


def _encode_hash(salt_hex: str, digest_hex: str,
                 iterations: int = PBKDF2_ITERATIONS) -> str:
    """Stored form: ``pbkdf2$<iterations>$<salt>$<digest>``; legacy rows are ``<salt>$<digest>``."""
    return f"{HASH_SCHEME}${int(iterations)}${salt_hex}${digest_hex}"


def _parse_hash(stored: str) -> tuple[str, str, int]:
    parts = str(stored or "").split("$")
    if len(parts) == 4 and parts[0] == HASH_SCHEME and parts[1].isdigit():
        return parts[2], parts[3], int(parts[1])
    if len(parts) == 2:
        return parts[0], parts[1], LEGACY_PBKDF2_ITERATIONS
    raise ValueError("unsupported password hash format")


def _verify(password: str, stored: str) -> tuple[bool, bool]:
    """Check ``password`` against a stored hash -> ``(ok, needs_rehash)``."""
    try:
        salt_hex, digest_hex, iterations = _parse_hash(stored)
        _, candidate = _hash(password, bytes.fromhex(salt_hex), iterations)
    except ValueError:
        return False, False
    ok = hmac.compare_digest(candidate, digest_hex)
    return ok, bool(ok and iterations < PBKDF2_ITERATIONS)


def _key_path(store: LocalStore) -> Path:
    return secretbox.key_path_for(store.path)


def _encrypt_password(store: LocalStore, password: str) -> str:
    """Reversible display copy; empty string when the key cannot be used."""
    if not password:
        return ""
    try:
        return secretbox.encrypt(str(password), secretbox.load_key(_key_path(store)))
    except Exception:  # noqa: BLE001 – login must not break because of display copy
        return ""


_UNSET: Any = object()
_SCOPE_KEYS = ("channels", "strategies")


def _clean_scope_list(value: Any) -> list[str]:
    out: list[str] = []
    if isinstance(value, (list, tuple)):
        for item in value:
            key = str(item or "").strip()
            if key and key not in out:
                out.append(key)
    return out


def _scope_json(feature_scope: Any) -> str:
    """Serialise a per-sub-user feature restriction; empty string = inherit."""
    if not isinstance(feature_scope, dict):
        return ""
    data: dict[str, list[str]] = {}
    for key in _SCOPE_KEYS:
        if isinstance(feature_scope.get(key), (list, tuple)):
            data[key] = _clean_scope_list(feature_scope.get(key))
    if not data:
        return ""
    return json.dumps(data, ensure_ascii=False)


def feature_scope_of(user: dict | None) -> dict[str, list[str]] | None:
    """Parsed per-user restriction: ``None`` = follows the tenant's full grants."""
    if not user:
        return None
    raw = user.get("feature_scope")
    if isinstance(raw, dict):
        parsed = raw
    else:
        text = str(raw or "").strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except (TypeError, json.JSONDecodeError):
            return None
    if not isinstance(parsed, dict):
        return None
    out: dict[str, list[str]] = {}
    for key in _SCOPE_KEYS:
        if isinstance(parsed.get(key), (list, tuple)):
            out[key] = _clean_scope_list(parsed.get(key))
    return out or None


def _public(row: dict) -> dict:
    out = {k: row.get(k) for k in ("id", "username", "display_name", "role", "active",
                                   "created_at", "updated_at", "tenant_id", "scope")}
    out["active"] = bool(row.get("active"))
    out["tenant_id"] = int(row.get("tenant_id") or 0)
    out["scope"] = str(row.get("scope") or customer_scope)
    out["has_password"] = bool(row.get("password_enc"))
    scope = feature_scope_of(row)
    out["feature_scope"] = scope
    out["restricted"] = scope is not None
    return out


def bootstrap_status(store: LocalStore) -> dict[str, Any]:
    rows = store._q("SELECT COUNT(*) AS n FROM users")
    count = int(rows[0]["n"]) if rows else 0
    platform_rows = store._q("SELECT COUNT(*) AS n FROM users WHERE scope = 'platform'")
    platform_count = int(platform_rows[0]["n"]) if platform_rows else 0
    return {"initialized": count > 0, "users": count, "platform_users": platform_count}


def migrate_legacy_admin(store: LocalStore) -> bool:
    """One-time upgrade: the old single-instance admin becomes the platform owner.

    Only runs when no platform account exists yet and a local admin (tenant 0)
    is present, so existing installations keep their login and gain the
    platform console.  New installs go through /api/iam/bootstrap instead.
    """
    platform_rows = store._q("SELECT id FROM users WHERE scope = 'platform' LIMIT 1")
    if platform_rows:
        return False
    rows = store._q(
        "SELECT id FROM users WHERE role = 'admin' AND tenant_id = 0 AND username = 'admin' "
        "ORDER BY id LIMIT 1")
    if not rows:
        return False
    uid = int(rows[0]["id"])
    store._exec("UPDATE users SET scope = 'platform', role = 'super_admin', updated_at = ? WHERE id = ?",
                (now_str(), uid))
    store.audit("platform_owner_migrated", "user", uid, {"from": "admin", "to": "super_admin"})
    return True


def create_user(store: LocalStore, *, username: str, password: str,
                role: str = "viewer", display_name: str = "",
                tenant_id: int = 0, scope: str = customer_scope,
                feature_scope: Any = None) -> dict:
    username = str(username or "").strip().lower()
    if not username:
        raise ValueError("用户名不能为空")
    if len(username) > 40 or not all(c.isalnum() or c in "._-@" for c in username):
        raise ValueError("用户名只能包含字母/数字/._-@（最多 40 位）")
    scope = scope if scope in (customer_scope, platform_scope) else customer_scope
    if scope == platform_scope:
        if role not in PLATFORM_ROLES:
            raise ValueError(f"平台角色必须是 {', '.join(PLATFORM_ROLES)}")
        tenant_id = 0
    else:
        if role not in ROLES:
            raise ValueError(f"角色必须是 {', '.join(ROLES)}")
        tenant_id = int(tenant_id or 0)
    if len(str(password or "")) < 6:
        raise ValueError("密码至少 6 位")
    # Only customer sub-users (non-admin) may be narrowed; tenant admins always
    # inherit the tenant's full grants so they can never lock themselves out.
    scope_json = _scope_json(feature_scope) if (scope == customer_scope and role != "admin") else ""
    pass_hash = _encode_hash(*_hash(str(password)))
    enc = _encrypt_password(store, str(password))
    try:
        uid = store._exec(
            "INSERT INTO users (username, display_name, pass_hash, role, active, created_at, updated_at, "
            "tenant_id, scope, password_enc, feature_scope) VALUES (?,?,?,?,1,?,?,?,?,?,?)",
            (username, str(display_name or username)[:60], pass_hash, role, now_str(), now_str(),
             tenant_id, scope, enc, scope_json),
        )
    except Exception as exc:  # UNIQUE constraint
        raise ValueError("用户名已存在") from exc
    store.audit("user_create", "user", uid, {"username": username, "role": role,
                                             "scope": scope, "tenant_id": tenant_id,
                                             "restricted": bool(scope_json)},
                tenant_id=int(tenant_id or 0))
    row = next((u for u in list_users(store) if u["id"] == uid), {})
    return row


def list_users(store: LocalStore, *, tenant_id: int | None = None,
               scope: str | None = None) -> list[dict]:
    sql, params = "SELECT * FROM users WHERE 1=1", []
    if scope:
        sql += " AND scope = ?"; params.append(str(scope))
    if tenant_id is not None:
        sql += " AND tenant_id = ? AND scope = 'customer'"; params.append(int(tenant_id))
    sql += " ORDER BY id"
    return [_public(r) for r in store._q(sql, tuple(params))]


def get_user(store: LocalStore, user_id: int) -> dict | None:
    rows = store._q("SELECT * FROM users WHERE id = ?", (int(user_id),))
    return _public(rows[0]) if rows else None


def update_user(store: LocalStore, user_id: int, *, role: str | None = None,
                active: bool | None = None, display_name: str | None = None,
                password: str | None = None, tenant_id: int | None = None,
                feature_scope: Any = _UNSET) -> dict:
    rows = store._q("SELECT * FROM users WHERE id = ?", (int(user_id),))
    if not rows:
        raise ValueError("用户不存在")
    target = rows[0]
    scope = str(target.get("scope") or customer_scope)
    fields, params = [], []
    new_role = target.get("role")
    if role is not None:
        allowed = PLATFORM_ROLES if scope == platform_scope else ROLES
        if role not in allowed:
            raise ValueError("角色无效")
        fields.append("role = ?"); params.append(role)
        new_role = role
    if active is not None:
        fields.append("active = ?"); params.append(1 if active else 0)
    if display_name is not None:
        fields.append("display_name = ?"); params.append(str(display_name)[:60])
    if tenant_id is not None and scope == customer_scope:
        fields.append("tenant_id = ?"); params.append(int(tenant_id or 0))
    if scope == customer_scope:
        if new_role == "admin":
            # Admin = tenant owner role: always full tenant grants.
            if feature_scope is not _UNSET or role == "admin":
                fields.append("feature_scope = ?"); params.append("")
        elif feature_scope is not _UNSET:
            fields.append("feature_scope = ?"); params.append(_scope_json(feature_scope))
    if password is not None:
        if len(str(password)) < 6:
            raise ValueError("密码至少 6 位")
        fields.append("pass_hash = ?"); params.append(_encode_hash(*_hash(str(password))))
        fields.append("password_enc = ?"); params.append(_encrypt_password(store, str(password)))
    if fields:
        fields.append("updated_at = ?"); params.append(now_str())
        params.append(user_id)
        store._exec(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", tuple(params))
    target_tid = int((tenant_id if (tenant_id is not None and scope == customer_scope) else target.get("tenant_id")) or 0)
    store.audit("user_update", "user", user_id, {"fields": len(fields) - 1}, tenant_id=target_tid)
    return get_user(store, user_id) or {}


def delete_user(store: LocalStore, user_id: int) -> None:
    rows = store._q("SELECT tenant_id FROM users WHERE id = ?", (int(user_id),))
    target_tid = int((rows[0].get("tenant_id") if rows else 0) or 0)
    store._exec("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    store._exec("DELETE FROM users WHERE id = ?", (user_id,))
    store.audit("user_delete", "user", user_id, {}, tenant_id=target_tid)


def authenticate(store: LocalStore, username: str, password: str) -> dict | None:
    rows = store._q("SELECT * FROM users WHERE username = ?", (str(username or "").strip().lower(),))
    pwd = str(password or "")
    if not rows:
        # Equalise timing: an unknown username should cost the same as a wrong password.
        _hash(pwd, b"\x00" * 16)
        return None
    row = rows[0]
    if not row.get("active"):
        return None
    ok, needs_rehash = _verify(pwd, row.get("pass_hash") or "")
    if not ok:
        return None
    # Best-effort upgrade on successful login: legacy cost / legacy format -> current
    # cost, and legacy hash-only users gain the super-admin display copy.
    sets, params = [], []
    if needs_rehash:
        sets.append("pass_hash = ?"); params.append(_encode_hash(*_hash(pwd)))
    if not row.get("password_enc"):
        enc = _encrypt_password(store, pwd)
        if enc:
            sets.append("password_enc = ?"); params.append(enc)
            row["password_enc"] = enc
    if sets:
        try:
            store._exec(f"UPDATE users SET {', '.join(sets)} WHERE id = ?",
                        tuple(params) + (row["id"],))
        except Exception:  # noqa: BLE001 – never fail a valid login on a best-effort upgrade
            pass
    return _public(row)


def issue_session(store: LocalStore, user: dict) -> str:
    token = uuid.uuid4().hex + secrets.token_hex(8)
    now = now_str()
    store._exec("INSERT INTO sessions (token, user_id, created_at, last_seen) VALUES (?,?,?,?)",
                (token, user["id"], now, now))
    cutoff = (datetime.now() - timedelta(seconds=_SESSION_RETENTION_SECONDS)).strftime("%Y-%m-%d %H:%M:%S")
    store._exec("DELETE FROM sessions WHERE last_seen < ?", (cutoff,))
    return token


def _parse_ts(text: Any) -> datetime | None:
    try:
        return datetime.strptime(str(text), "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def _idle_limit_seconds(scope: str) -> int:
    return PLATFORM_SESSION_IDLE_SECONDS if scope == platform_scope else SESSION_IDLE_SECONDS


def user_for_token(store: LocalStore, token: str | None) -> dict | None:
    if not token:
        return None
    rows = store._q(
        "SELECT u.*, s.last_seen AS session_last_seen FROM sessions s "
        "JOIN users u ON u.id = s.user_id "
        "WHERE s.token = ? AND u.active = 1", (str(token),))
    if not rows:
        return None
    row = rows[0]
    scope = str(row.get("scope") or customer_scope)
    seen = _parse_ts(row.get("session_last_seen"))
    if seen is None or (datetime.now() - seen).total_seconds() > _idle_limit_seconds(scope):
        # Idle timeout: drop the token so it can never be replayed.
        store._exec("DELETE FROM sessions WHERE token = ?", (str(token),))
        store.audit("session_expired", "user", row.get("id"), {"scope": scope},
                    tenant_id=int(row.get("tenant_id") or 0) if scope != platform_scope else 0)
        return None
    store._exec("UPDATE sessions SET last_seen = ? WHERE token = ?", (now_str(), str(token)))
    return _public(row)


def revoke_session(store: LocalStore, token: str) -> None:
    store._exec("DELETE FROM sessions WHERE token = ?", (str(token),))


def revoke_user_sessions(store: LocalStore, user_id: int) -> None:
    store._exec("DELETE FROM sessions WHERE user_id = ?", (int(user_id),))


def perm_set(user: dict | None) -> set[str]:
    if not user:
        return set(_ROLE_PERMS["viewer"])
    scope = str(user.get("scope") or customer_scope)
    role = str(user.get("role") or "")
    if scope == platform_scope:
        return set(_PLATFORM_PERMS.get(role, set()))
    return set(_ROLE_PERMS.get(role, _ROLE_PERMS["viewer"]))


def can(user: dict | None, action: str) -> bool:
    perms = perm_set(user)
    return "*" in perms or action in perms


def require(user: dict | None, action: str) -> None:
    if not can(user, action):
        raise PermissionError(f"当前角色无权执行：{action}")


# ---- super-admin-only password disclosure & reset -------------------------

def reveal_password(store: LocalStore, user_id: int) -> str:
    """Decrypt the stored display copy.  Callers MUST enforce super_admin + audit."""
    rows = store._q("SELECT id, username, password_enc FROM users WHERE id = ?", (int(user_id),))
    if not rows:
        raise ValueError("用户不存在")
    enc = str(rows[0].get("password_enc") or "")
    if not enc:
        raise ValueError("该账号尚未保存可查看的密码副本（历史账号或仅哈希）；重置密码后即可查看")
    try:
        return secretbox.decrypt(enc, secretbox.load_key(_key_path(store)))
    except ValueError as exc:
        raise ValueError(f"无法解密：{exc}") from exc


def change_password(store: LocalStore, user_id: int, old_password: str, new_password: str,
                    keep_token: str | None = None) -> dict:
    """Self-service password change: verify the current password, then rotate it.

    Other sessions of the account are revoked; the caller's current session can
    be preserved via ``keep_token`` so the admin stays logged in.
    """
    rows = store._q("SELECT * FROM users WHERE id = ?", (int(user_id),))
    if not rows:
        raise ValueError("用户不存在")
    row = rows[0]
    ok, _ = _verify(str(old_password or ""), row.get("pass_hash") or "")
    if not ok:
        raise ValueError("当前密码不正确")
    new_pwd = str(new_password or "")
    if len(new_pwd) < 6:
        raise ValueError("新密码至少 6 位")
    if new_pwd == str(old_password or ""):
        raise ValueError("新密码不能与当前密码相同")
    user = update_user(store, user_id, password=new_pwd)
    if keep_token:
        store._exec("DELETE FROM sessions WHERE user_id = ? AND token != ?",
                    (int(user_id), str(keep_token)))
    else:
        revoke_user_sessions(store, user_id)
    store.audit("user_change_password", "user", user_id, {"username": row.get("username")},
                tenant_id=int(row.get("tenant_id") or 0))
    return user


def reset_password(store: LocalStore, user_id: int, new_password: str | None = None) -> tuple[dict, str]:
    """Set a new password chosen by the operator (never auto-generated)."""
    rows = store._q("SELECT * FROM users WHERE id = ?", (int(user_id),))
    if not rows:
        raise ValueError("用户不存在")
    pwd = str(new_password or "").strip()
    if not pwd:
        raise ValueError("请手动设置新密码（至少 6 位）")
    if len(pwd) < 6:
        raise ValueError("密码至少 6 位")
    user = update_user(store, user_id, password=pwd)
    revoke_user_sessions(store, user_id)
    store.audit("user_reset_password", "user", user_id, {"username": rows[0].get("username")},
                tenant_id=int(rows[0].get("tenant_id") or 0))
    add_note = getattr(store, "add_notification", None)
    if callable(add_note):
        try:
            add_note(tenant_id=int(rows[0].get("tenant_id") or 0), kind="security",
                     title=f"账号密码已重置：{rows[0].get('username')}",
                     body="如非本人或管理员操作，请立即联系平台管理员。")
        except Exception:  # noqa: BLE001 – notification is best-effort
            pass
    return user, pwd


ROLE_OPTIONS = [{"value": k, "label": v["label"], "rank": v["rank"]} for k, v in ROLES.items()]
PLATFORM_ROLE_OPTIONS = [{"value": k, "label": v["label"], "rank": v["rank"]}
                         for k, v in PLATFORM_ROLES.items()]


def current_user(handler: Any, store: LocalStore) -> dict[str, Any]:
    """Resolve the caller from the X-Session header (token, never a cookie)."""
    token = handler.headers.get("X-Session") if getattr(handler, "headers", None) else None
    user = user_for_token(store, token)
    if not user:
        return {"user": None, "authenticated": False,
                "bootstrap": bootstrap_status(store),
                "perms": sorted(perm_set(None)),
                "roles": ROLE_OPTIONS}
    return {"user": user, "authenticated": True,
            "bootstrap": bootstrap_status(store),
            "perms": sorted(perm_set(user)),
            "roles": ROLE_OPTIONS}
