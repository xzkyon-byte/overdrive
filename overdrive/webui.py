"""Local-only web console for the toolkit.

Binds 127.0.0.1 only, ships no external assets, and keeps the same
dry-run-by-default rule as the CLI. Nothing is sent to third-party services
unless the operator explicitly turns on live mode in the UI.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import __version__
from . import (adapters, creative, fatigue, growth, iam, learning, meta,
               platforms as platform_hub, reports, resources as resource_hub,
               rules, safety, signals, targets as target_hub, tenancy, vault)
from .appstore import LocalStore
from .client import GraphAPIError, make_client
from .config import ConfigError, PLACEHOLDER_TOKENS, load_settings, require_live_credentials
from .form import form_to_task
from .jobs import JobManager
from .queue import Ledger, TaskRunner, build_plan, preflight
from .sdk_bridge import sdk_available
from .storage import JobStore
from .throttle import LoginThrottle

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("ADDESK_DB") or (ROOT / "data" / "addesk.db"))
DATA_DIR = DB_PATH.parent
VAULT_PATH = DATA_DIR / "token.dpapi"
ASSET_DIR = DATA_DIR / "assets"
STORE = LocalStore(DB_PATH)
iam.migrate_legacy_admin(STORE)
JOBS = JobManager(JobStore(DB_PATH), app_store=STORE)
WEB = ROOT / "web"
CONFIG_PATH = ROOT / "config.json"
USER_TASKS_PATH = ROOT / "tasks.json"
EXAMPLE_TASKS_PATH = ROOT / "tasks.example.json"
MAX_UPLOAD = 200 * 1024 * 1024
MAX_JSON_BODY = 2 * 1024 * 1024
UPLOAD_CHUNK = 1024 * 1024
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}

# 登录 / 初始化限速：同一 用户名(或 bootstrap)+来源IP 在 15 分钟内失败 10 次即临时锁定
LOGIN_THROTTLE = LoginThrottle(limit=10, window=15 * 60)

# 同源单页应用，无外部 CDN；脚本全部为本站文件，样式含少量内联 style 属性
CSP_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'self'"
)


class PayloadTooLarge(Exception):
    """Request body exceeds the configured limit (mapped to HTTP 413)."""


def _tasks_path() -> Path:
    return USER_TASKS_PATH if USER_TASKS_PATH.is_file() else EXAMPLE_TASKS_PATH


def _config_path() -> Path:
    return CONFIG_PATH


def _read_vault() -> dict:
    if not VAULT_PATH.is_file():
        return {}
    try:
        raw = vault.unprotect(VAULT_PATH.read_text(encoding="utf-8").strip())
    except Exception:
        return {}
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {"access_token": str(data)}
    except json.JSONDecodeError:
        return {"access_token": raw}


def _write_vault(data: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    VAULT_PATH.write_text(vault.protect(json.dumps(data, ensure_ascii=False)), encoding="utf-8")


def _settings():
    p = _config_path()
    settings = load_settings(p if p.is_file() else None)
    secrets = _read_vault()
    if secrets.get("access_token"):
        settings.access_token = secrets["access_token"]
    if secrets.get("app_secret"):
        settings.app_secret = secrets["app_secret"]
    return settings


def _platform_ctx() -> platform_hub.PlatformContext:
    return platform_hub.PlatformContext(
        data_dir=DATA_DIR,
        config_path=_config_path(),
        get_settings=_settings,
        read_vault=_read_vault,
        write_vault=_write_vault,
        audit=STORE.audit,
    )


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _text_response(handler: BaseHTTPRequestHandler, status: int, text: str,
                   content_type: str, filename: str | None = None) -> None:
    body = text.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    if filename:
        handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _q1(query: dict, key: str, default: str = "") -> str:
    return ((query.get(key) or [default])[0] or default).strip()


def _internal_error(handler: BaseHTTPRequestHandler, exc: Exception) -> None:
    """Log the traceback server-side; the client only gets a generic message + ref."""
    ref = uuid.uuid4().hex[:8]
    sys.stderr.write(f"[console] internal error {ref}: {exc!r}\n{traceback.format_exc()}\n")
    _json_response(handler, 500, {"error": "服务器内部错误，请稍后重试", "ref": ref})


_RUN_SUMMARY_CACHE: dict[str, tuple[float, int, dict[str, Any]]] = {}


def _ledger_dir(settings) -> Path:
    ledger = Path(settings.ledger_dir)
    if not ledger.is_absolute():
        ledger = ROOT / ledger
    return ledger


# ---- scheduled report snapshots (定时报表) ---------------------------------

_DRAMA_STATUSES = ("active", "paused", "archived")


def _reports_dir(settings) -> Path:
    return _ledger_dir(settings) / "reports"


def _report_snapshot_meta(path: Path) -> dict[str, Any]:
    st = path.stat()
    return {"file": path.name, "size": st.st_size,
            "created_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")}


def _list_report_snapshots(settings, tenant_id: int | None) -> list[dict[str, Any]]:
    out_dir = _reports_dir(settings)
    if not out_dir.is_dir():
        return []
    files = [f for f in out_dir.glob("*.csv") if f.is_file()]
    if tenant_id is not None:
        prefix = f"t{int(tenant_id)}-"
        files = [f for f in files if f.name.startswith(prefix)]
    files.sort(key=lambda f: f.name, reverse=True)
    return [_report_snapshot_meta(f) for f in files[:50]]


def _schedule_due(schedule: dict[str, Any], now: datetime | None = None) -> bool:
    if not schedule.get("enabled"):
        return False
    last = str(schedule.get("last_run_at") or "")
    if not last:
        return True
    try:
        last_dt = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return True
    minutes = max(30, int(schedule.get("cadence_minutes") or 1440))
    return (now or datetime.now()) - last_dt >= timedelta(minutes=minutes)


def _run_report_schedule(schedule: dict[str, Any]) -> dict[str, Any]:
    """Write one CSV snapshot for a schedule into <ledger>/reports and notify the tenant."""
    settings = _settings()
    tid = int(schedule.get("tenant_id") or 0)
    group_by = str(schedule.get("group_by") or "date")
    if group_by not in STORE.REPORT_SCHEDULE_GROUP_BY:
        group_by = "date"
    days = max(1, min(90, int(schedule.get("days") or 7)))
    until_d = datetime.now().date()
    since_d = until_d - timedelta(days=days - 1)
    platform = str(schedule.get("platform") or "").strip() or None
    account_ids = _tenant_account_ids(tid) if tid > 0 else None
    data = reports.summarize(STORE, since=since_d.isoformat(), until=until_d.isoformat(),
                             group_by=group_by, platform=platform, account_ids=account_ids)
    rows = data.get("rows") or []
    out_dir = _reports_dir(settings)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"t{tid}-s{int(schedule.get('id') or 0)}-{stamp}.csv"
    (out_dir / name).write_text("\ufeff" + reports.csv_lines(rows), encoding="utf-8")
    STORE.touch_report_schedule_run(int(schedule.get("id") or 0),
                                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    STORE.audit("report_schedule_run", "report_schedule", schedule.get("id"),
                {"name": schedule.get("name"), "file": name, "rows": len(rows)}, tenant_id=tid)
    STORE.add_notification(tenant_id=tid, kind="report",
                           title=f"定时报表已生成：{schedule.get('name')}",
                           body=f"{len(rows)} 行 · {name}", link="#reports")
    return {"file": name, "rows": len(rows)}


def run_due_report_schedules(now: datetime | None = None) -> int:
    """Run every due snapshot schedule once; returns how many ran."""
    ran = 0
    for schedule in STORE.list_report_schedules():
        if not _schedule_due(schedule, now):
            continue
        try:
            _run_report_schedule(schedule)
            ran += 1
        except Exception as exc:  # noqa: BLE001 – one broken schedule must not stop the rest
            sys.stderr.write(f"[console] report schedule #{schedule.get('id')} failed: {exc!r}\n")
    return ran


def _schedule_loop() -> None:
    while True:
        try:
            run_due_report_schedules()
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write(f"[console] schedule loop error: {exc!r}\n")
        time.sleep(30)


# ---------------------------------------------------------------------------
# Tenancy, entitlements and customer data scoping
# ---------------------------------------------------------------------------

_FIRST_ACCOUNT_FIELD = {p["id"]: p["account_fields"][0]["key"] for p in platform_hub.registry()}

# A customer strategy protects these API path prefixes (first match wins).
_STRATEGY_PATH_PREFIXES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("cross_scale", ("/api/resources/cross-preview",)),
    ("resource_pools", ("/api/resources", "/api/strategies")),
    ("auto_rules", ("/api/rules",)),
    ("guardrails", ("/api/safety",)),
    ("fatigue_signals", ("/api/signals", "/api/creative", "/api/learning")),
    ("growth_plan", ("/api/growth",)),
    ("report_export", ("/api/reports/export", "/api/reports/schedules")),
)


def _is_platform_user(user: dict | None) -> bool:
    return bool(user) and user.get("scope") == "platform"


# Platform-team accounts (super_admin / platform_op) are management-only:
# tenant provisioning, customer users & entitlements, and viewing customer ad
# data through the platform console.  Advertising operations (creating ads,
# tasks/jobs, resources, rules, assets, operations reports endpoints, ...) are
# for customer accounts — a platform member who wants to run ads creates a
# customer (tenant) + customer user account for themselves and logs in as that
# customer account.
_PLATFORM_MGMT_EXACT = frozenset({
    "/api/iam/me", "/api/iam/login", "/api/iam/logout", "/api/iam/bootstrap",
    "/api/iam/users", "/api/iam/roles",
    "/api/doctor", "/api/audit", "/api/notifications",
})
_PLATFORM_MGMT_PREFIXES = ("/api/platform/",)
PLATFORM_AD_OPS_DENIED = (
    "平台账号仅用于客户开通、用户与权限授权以及查看客户数据，不能使用广告投放功能；"
    "如需投放广告，请在「平台后台 → 客户管理」为自己创建一个客户及客户用户账号，再用该客户账号登录"
)


def _platform_mgmt_endpoint(path: str) -> bool:
    """Whether a platform-team account may call this API path."""
    if path in _PLATFORM_MGMT_EXACT:
        return True
    return any(path.startswith(p) for p in _PLATFORM_MGMT_PREFIXES)


def _block_platform_ad_ops(user: dict | None, path: str) -> None:
    """Deny advertising-side APIs for platform accounts (management-only guard)."""
    if _is_platform_user(user) and not _platform_mgmt_endpoint(path):
        raise PermissionError(PLATFORM_AD_OPS_DENIED)


def _tenant_of(user: dict | None) -> dict | None:
    if not user or _is_platform_user(user):
        return None
    return tenancy.get_tenant(STORE, int(user.get("tenant_id") or 0))


def _tenant_id_of(user: dict | None) -> int:
    if not user or _is_platform_user(user):
        return 0
    return int(user.get("tenant_id") or 0)


def _scope_tid(user: dict | None) -> int | None:
    """Tenant scope for list queries.

    * ``None`` – platform team: all rows (no tenant filter).
    * ``>= 0`` – one tenant's rows (``0`` = anonymous guest / demo rows only).
    * ``-1``  – nothing visible (customer account without a tenant).
    """
    if _is_platform_user(user):
        return None
    if not user:
        return 0
    tid = int(user.get("tenant_id") or 0)
    return tid if tid > 0 else -1


def _platform_accounts_raw() -> list[dict]:
    path = DATA_DIR / "platforms.json"
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    platforms = raw.get("platforms") if isinstance(raw, dict) else None
    if not isinstance(platforms, dict):
        return []
    out: list[dict] = []
    for pid, entry in platforms.items():
        if not isinstance(entry, dict):
            continue
        key = _FIRST_ACCOUNT_FIELD.get(pid)
        for acc in entry.get("accounts") or []:
            if not isinstance(acc, dict):
                continue
            fields = acc.get("fields") if isinstance(acc.get("fields"), dict) else {}
            primary = str(fields.get(key) or "").strip() if key else ""
            out.append({"platform": pid, "record_id": str(acc.get("id") or ""),
                        "primary": primary, "tenant_id": int(acc.get("tenant_id") or 0),
                        "name": str(acc.get("name") or "")})
    return out


def _tenant_account_ids(tenant_id: int, channels: set[str] | None = None) -> set[str]:
    return {r["primary"] for r in _platform_accounts_raw()
            if int(r.get("tenant_id") or 0) == int(tenant_id) and r.get("primary")
            and (channels is None or str(r.get("platform") or "") in channels)}


def _account_owner_tid(account_id: str) -> int:
    key = str(account_id or "").strip()
    for row in _platform_accounts_raw():
        if row.get("primary") == key:
            return int(row.get("tenant_id") or 0)
    return 0


def _scoped_account_ids(user: dict | None) -> set[str] | None:
    """Insight account ids visible to ``user`` (``None`` = unrestricted)."""
    if _is_platform_user(user):
        return None
    if not user:
        return {str(r["account_id"]) for r in STORE._q("SELECT DISTINCT account_id FROM insights")
                if _account_owner_tid(str(r["account_id"])) == 0}
    tid = int(user.get("tenant_id") or 0)
    if tid <= 0:
        return set()
    # Sub-users may be narrowed to a subset of the tenant's channels: only
    # those channels' accounts (and their insights / reports) stay visible.
    channels = (_allowed_sets(user) or (set(), set()))[0]
    return _tenant_account_ids(tid, channels)


def _account_visible(user: dict | None, account_id: str) -> bool:
    if _is_platform_user(user):
        return True
    scope = _scoped_account_ids(user)
    return bool(scope) and str(account_id or "").strip() in scope


def _account_record_visible(user: dict | None, pid: str, record_id: str) -> bool:
    """Whether a platform account record (platforms.json id) belongs to the caller."""
    if _is_platform_user(user):
        return True
    tid = _scope_tid(user)
    if tid is None or tid < 0:
        return tid is None
    for row in _platform_accounts_raw():
        if row["platform"] == pid and row["record_id"] == record_id:
            return int(row["tenant_id"]) == tid
    return False


def _validate_document_scope(user: dict | None, document: Any) -> None:
    """Customer tasks may only target their own accounts and enabled channels."""
    if _is_platform_user(user) or not user:
        return
    channels, _ = _allowed_sets(user) or (set(), set())
    tasks = (document or {}).get("tasks") if isinstance(document, dict) else None
    for task in tasks or []:
        if not isinstance(task, dict):
            continue
        plat = str(task.get("platform") or "facebook")
        if plat in tenancy.CHANNEL_LABELS and plat not in channels:
            raise PermissionError(
                f"未开通渠道「{tenancy.CHANNEL_LABELS.get(plat, plat)}」，请联系平台管理员开通")
        acc = str(task.get("account_id") or "").strip()
        if not acc and isinstance(task.get("values"), dict):
            acc = str(task["values"].get("account_id") or "").strip()
        if not acc:
            raise PermissionError("任务缺少投放账户；请使用本客户名下的广告账户")
        if not _account_visible(user, acc):
            raise PermissionError(f"投放账户 {acc} 不属于当前客户或未开通，请先在「渠道接入」添加自有账户")


def _allowed_sets(user: dict | None) -> tuple[set[str], set[str]] | None:
    """(channels, strategies) for restricted callers; ``None`` = unrestricted.

    Customer users start from their tenant's entitlements (set by the platform
    operator) and, for sub-users with a ``feature_scope``, are further narrowed
    to that subset (set by the tenant admin).  Narrowing only intersects — a
    sub-user can never exceed what the tenant bought.
    """
    if _is_platform_user(user):
        return None
    if not user:  # anonymous demo guest: catalog visible, data limited to tenant 0
        return set(tenancy.CHANNEL_IDS), set(tenancy.STRATEGY_KEYS)
    tenant = _tenant_of(user)
    feat = tenancy.allowed_features(tenant)
    channels, strategies = set(feat["channels"]), set(feat["strategies"])
    scope = iam.feature_scope_of(user)
    if scope is not None:
        if "channels" in scope:
            channels &= set(scope["channels"])
        if "strategies" in scope:
            strategies &= set(scope["strategies"])
    return channels, strategies


def _recompute_platform_summary(items: list[dict]) -> dict:
    return {
        "total": len(items),
        "adapter_ready": sum(1 for i in items if i.get("adapter_ready")),
        "live_execution_ready": sum(1 for i in items if i.get("live_execution")),
        "settings_total": sum((i.get("adapter_info") or {}).get("settings_count", 0) for i in items),
        "connected": sum(1 for i in items if i.get("status") == "connected"),
        "configured": sum(1 for i in items if i.get("status") in ("connected", "configured")),
        "partial": sum(1 for i in items if i.get("status") == "partial"),
        "unconfigured": sum(1 for i in items if i.get("status") == "unconfigured"),
        "accounts_total": sum(int(i.get("accounts_count") or 0) for i in items),
        "accounts_by_platform": {i["id"]: i["accounts_count"] for i in items if i.get("accounts_count")},
        "live_ready": [i["id"] for i in items if i.get("live_ready")],
    }


def _filter_platform_state(state: dict, user: dict | None) -> dict:
    if _is_platform_user(user):
        return state
    tid = _scope_tid(user)
    out = dict(state)
    accounts: list[dict] = []
    for a in state.get("accounts") or []:
        owner = int(a.get("tenant_id") or 0)
        if (tid is None) or (tid >= 0 and owner == tid):
            accounts.append(dict(a))
    if accounts and not any(a.get("default") for a in accounts):
        accounts[0]["default"] = True
    out["accounts"] = accounts
    out["accounts_count"] = len(accounts)
    out["default_account"] = next((a for a in accounts if a.get("default")), accounts[0] if accounts else None)
    return out


def _scope_platforms_payload(data: dict, user: dict | None) -> dict:
    if _is_platform_user(user):
        return data
    allowed = _allowed_sets(user)
    channels = allowed[0] if allowed else set()
    items = [_filter_platform_state(it, user) for it in (data.get("platforms") or [])
             if it.get("id") in channels]
    return {"platforms": items, "summary": _recompute_platform_summary(items), "store": ""}


def _tenant_row_visible(user: dict | None, row: dict | None) -> bool:
    """Whether a row that carries ``tenant_id`` belongs to the caller's scope."""
    if _is_platform_user(user):
        return True
    tid = _scope_tid(user)
    if tid is None:
        return True
    if tid < 0:
        return False
    return int((row or {}).get("tenant_id") or 0) == tid


def _job_platforms_ok(user: dict | None, job: dict) -> bool:
    """A sub-user narrowed to some channels must not see jobs touching others."""
    if _is_platform_user(user) or not user:
        return True
    plats = job.get("platforms")
    if not isinstance(plats, list) or not plats:
        return True
    channels, _ = _allowed_sets(user) or (set(), set())
    return all(str(p) in channels for p in plats)


def _job_visible(user: dict | None, job: dict) -> bool:
    if _is_platform_user(user):
        return True
    tid = _scope_tid(user)
    if tid is None:
        return True
    if tid < 0:
        return False
    if int(job.get("tenant_id") or 0) != tid:
        return False
    return _job_platforms_ok(user, job)


def _scoped_jobs(user: dict | None, *, brief: bool = True) -> list[dict]:
    jobs = JOBS.list(brief=brief)
    if _is_platform_user(user):
        return jobs
    tid = _scope_tid(user)
    if tid is None:
        return jobs
    if tid < 0:
        return []
    return [j for j in jobs
            if int(j.get("tenant_id") or 0) == tid and _job_platforms_ok(user, j)]


def _scoped_ledger_names(user: dict | None) -> set[str] | None:
    """Ledger file names a restricted caller may list (``None`` = all)."""
    if _is_platform_user(user):
        return None
    tid = _scope_tid(user)
    if tid is None:
        return None
    if tid < 0:
        return set()
    names: set[str] = set()
    for job in JOBS.list(brief=False):
        if (int(job.get("tenant_id") or 0) == tid and job.get("ledger")
                and _job_platforms_ok(user, job)):
            names.add(Path(str(job["ledger"])).name)
    return names


def _tenant_doctor(settings: Any, user: dict | None) -> dict:
    tid = _scope_tid(user)
    pl = _scope_platforms_payload(platform_hub.list_platforms(_platform_ctx()), user)
    scope = _scoped_account_ids(user) or set()
    rows = [r for r in STORE.insights() if str(r.get("account_id") or "") in scope]
    asset_list = STORE.list_assets(tenant_id=tid if tid is not None else None)
    return {
        "version": __version__, "python": sys.version.split()[0],
        "config_exists": _config_path().is_file(), "config_path": "（仅平台管理员可见）",
        "settings": settings.redacted(), "base_url": settings.base_url, "db_path": "",
        "vault": {"configured": False, "scheme": "hidden", "fields": [],
                  "token_from_vault": False, "secret_from_vault": False},
        "credentials": {"token_set": settings.access_token not in PLACEHOLDER_TOKENS,
                        "token_placeholder": False, "app_id_set": bool(settings.app_id),
                        "app_secret_set": settings.app_secret not in PLACEHOLDER_TOKENS,
                        "account_set": bool(settings.account_id), "page_set": bool(settings.page_id)},
        "live_ready": bool(settings.access_token not in PLACEHOLDER_TOKENS and settings.account_id),
        "env_overrides": [],
        "storage": {"db_exists": True, "db_bytes": DB_PATH.stat().st_size if DB_PATH.is_file() else 0,
                    "assets": len(asset_list),
                    "templates": len(STORE.list_templates(tenant_id=tid if tid is not None else None)),
                    "rules": len(STORE.list_rules(tenant_id=tid if tid is not None else None)),
                    "reports": len(rows)},
        "sdk_installed": sdk_available(), "mode": "dry-run by default", "scope": "tenant",
        "platforms_summary": pl.get("summary"),
    }


def _uses_cbo(value: Any) -> bool:
    """True when a rule config / task document / form relies on CBO (campaign budget)."""
    if isinstance(value, dict):
        budget = value.get("budget")
        if isinstance(budget, dict) and str(budget.get("strategy") or "") == "campaign":
            return True
        scope = value.get("scope")
        if isinstance(scope, dict) and bool(scope.get("cbo")):
            return True
        return any(_uses_cbo(v) for v in value.values())
    if isinstance(value, list):
        return any(_uses_cbo(v) for v in value)
    return False


def _entitlement_msg(user: dict | None, kind: str, key: str) -> str:
    """Explain whether a block comes from the platform grant or the tenant admin's narrowing."""
    tenant = _tenant_of(user) if (user and not _is_platform_user(user)) else None
    granted = tenancy.allowed_features(tenant) if tenant else {"channels": set(), "strategies": set()}
    if kind == "channel":
        label = tenancy.CHANNEL_LABELS.get(key, key)
        if key in granted["channels"]:
            return f"子用户未被分配渠道「{label}」，请联系本客户管理员在「用户与权限」中调整"
        return f"未开通渠道「{label}」，请联系平台管理员开通"
    label = tenancy.STRATEGY_LABELS.get(key, key)
    if key in granted["strategies"]:
        return f"子用户未被分配高级策略「{label}」，请联系本客户管理员在「用户与权限」中调整"
    return f"未开通高级策略「{label}」，请联系平台管理员开通"


def _enforce_entitlement(user: dict | None, path: str, *, query: dict | None = None,
                         body: dict | None = None) -> None:
    """Gate a customer user by the channels / advanced strategies bought for its tenant."""
    if _is_platform_user(user) or not user:
        return
    tenant = _tenant_of(user)
    if not tenant:
        raise PermissionError("该账号尚未归属任何客户，请联系平台管理员")
    if not tenancy.tenant_usable(tenant):
        raise PermissionError("客户已停用或已到期，请联系平台管理员续期")
    channels, strategies = _allowed_sets(user) or (set(), set())
    query = query or {}
    is_write = body is not None
    body = body if isinstance(body, dict) else {}

    m = re.match(r"^/api/platforms/([a-z0-9_]+)(?:/|$)", path)
    if m and m.group(1) in tenancy.CHANNEL_LABELS:
        pid = m.group(1)
        if pid not in channels:
            raise PermissionError(_entitlement_msg(user, "channel", pid))
        # Channel-level credential writes / connection tests belong to the platform team
        # (GET state stays readable so customers can see their own accounts).
        if is_write and (path == f"/api/platforms/{pid}" or path == f"/api/platforms/{pid}/test"):
            raise PermissionError("渠道凭据与连通性测试仅平台管理员可操作；客户可在已开通渠道下管理自己的投放账户")
    if (path.startswith("/api/meta") or path == "/api/form-to-task") and "facebook" not in channels:
        raise PermissionError(_entitlement_msg(user, "channel", "facebook"))
    if path == "/api/status/translate":
        plat = str((query.get("platform") or [""])[0] or body.get("platform") or "")
        if plat and plat in tenancy.CHANNEL_LABELS and plat not in channels:
            raise PermissionError(_entitlement_msg(user, "channel", plat))

    for key, prefixes in _STRATEGY_PATH_PREFIXES:
        if any(path.startswith(p) for p in prefixes) and key not in strategies:
            raise PermissionError(_entitlement_msg(user, "strategy", key))

    live_query = str((query.get("live") or [""])[0] or "").lower() in ("1", "true", "yes")
    if (bool(body.get("live")) or live_query) and "live_exec" not in strategies:
        raise PermissionError(_entitlement_msg(user, "strategy", "live_exec") + "；当前仅可使用干跑模式")

    if path in ("/api/rules", "/api/form-to-task", "/api/preview", "/api/jobs/start", "/api/run"):
        if _uses_cbo(body) and "cbo_abo" not in strategies:
            raise PermissionError(_entitlement_msg(user, "strategy", "cbo_abo") + "（系列预算 CBO）")


def _tenant_key(user: dict | None, key: str) -> str:
    """Namespace safety/signal config keys per tenant so configs never mix."""
    tid = _scope_tid(user)
    if tid is None:
        return str(key)
    return f"t{max(tid, 0)}:{key}"


def _user_limit_ok(tenant: dict | None, extra: int = 1) -> None:
    if not tenant:
        raise PermissionError("客户不存在")
    limit = int((tenancy.normalize_features(tenant.get("features")).get("limits") or {}).get("max_users") or 0)
    if limit <= 0:
        return
    rows = STORE._q("SELECT COUNT(*) AS n FROM users WHERE tenant_id = ? AND scope = 'customer'",
                    (int(tenant["id"]),))
    count = int(rows[0]["n"]) if rows else 0
    if count + extra > limit:
        raise PermissionError(f"该客户已达用户数上限（{limit}），请调整额度后再添加")


def _is_tenant_admin(user: dict | None) -> bool:
    """Customer-side administrator (tenant owner account provisioned by platform)."""
    return (bool(user) and not _is_platform_user(user)
            and user.get("role") == "admin" and iam.can(user, "manage.users"))


# Customer admins may only create/manage sub-users (these roles); tenant admin
# accounts themselves are provisioned & managed by the platform team.
SUB_USER_ROLES: tuple[str, ...] = ("viewer", "analyst", "operator")


def _scope_in_body(body: dict) -> bool:
    """True when the request explicitly carries a channel/strategy restriction."""
    raw = body.get("feature_scope") if isinstance(body.get("feature_scope"), dict) else body
    return (isinstance(raw.get("channels"), (list, tuple))
            or isinstance(raw.get("strategies"), (list, tuple)))


def _parse_user_scope(body: dict, tenant: dict | None) -> dict[str, list[str]] | None:
    """Validate a sub-user's requested visible channels/strategies against the tenant.

    Returns ``None`` when the selection equals the tenant's full enabled set
    (meaning "inherit the customer's grants", including future additions), else
    an explicit subset dict.  Anything outside the tenant's entitlements is
    rejected so a customer admin can never widen access.
    """
    if not isinstance(tenant, dict):
        raise PermissionError("客户不存在，无法设置子用户权限")
    raw = body.get("feature_scope") if isinstance(body.get("feature_scope"), dict) else body
    has_ch = isinstance(raw.get("channels"), (list, tuple))
    has_st = isinstance(raw.get("strategies"), (list, tuple))
    if not has_ch and not has_st:
        return None
    feat = tenancy.normalize_features(tenant.get("features"))
    out: dict[str, list[str]] = {}
    if has_ch:
        wanted = [str(x or "").strip() for x in raw.get("channels") or []]
        bad = [x for x in wanted if x not in set(feat["channels"])]
        if bad:
            label = tenancy.CHANNEL_LABELS.get(bad[0], bad[0] or "未知渠道")
            raise ConfigError(f"不能分配未开通渠道「{label}」：该渠道未对当前客户开通")
        chosen = [x for x in feat["channels"] if x in set(wanted)]
        if set(chosen) != set(feat["channels"]):
            out["channels"] = chosen
    if has_st:
        wanted = [str(x or "").strip() for x in raw.get("strategies") or []]
        bad = [x for x in wanted if x not in set(feat["strategies"])]
        if bad:
            label = tenancy.STRATEGY_LABELS.get(bad[0], bad[0] or "未知策略")
            raise ConfigError(f"不能分配未开通策略「{label}」：该策略未对当前客户开通")
        chosen = [x for x in feat["strategies"] if x in set(wanted)]
        if set(chosen) != set(feat["strategies"]):
            out["strategies"] = chosen
    return out or None


def _tasks_visible_to(user: dict | None, document: Any) -> Any:
    """Filter the shared tenant task document down to a sub-user's channels."""
    if not isinstance(document, dict) or _is_platform_user(user) or not user:
        return document
    scope = iam.feature_scope_of(user)
    if scope is None or "channels" not in scope:
        return document
    channels, _ = _allowed_sets(user) or (set(), set())
    tasks = document.get("tasks")
    if not isinstance(tasks, list):
        return document
    out = dict(document)
    out["tasks"] = [t for t in tasks
                    if isinstance(t, dict) and str(t.get("platform") or "facebook") in channels]
    return out


def _iam_payload(handler: Any, user: dict | None) -> dict:
    data = iam.current_user(handler, STORE)
    is_platform = _is_platform_user(user)
    tenant = _tenant_of(user) if user and not is_platform else None
    feat = tenancy.features_summary(tenant["features"]) if tenant else {"channels": [], "strategies": [], "limits": {"max_users": 0, "max_accounts": 0}}
    if tenant:
        enabled = tenancy.normalize_features(tenant["features"])
        feat["channel_options"] = [
            {"id": c["id"], "label": c["label"], "name": c["name"], "color": c.get("color") or "#0a84ff"}
            for c in tenancy.CHANNELS if c["id"] in enabled["channels"]]
        feat["strategy_options"] = [
            {"key": s["key"], "label": s["label"], "desc": s.get("desc") or ""}
            for s in tenancy.STRATEGIES if s["key"] in enabled["strategies"]]
    # Effective grants for THIS account: tenant grants intersected with any
    # per-sub-user feature_scope the tenant admin configured.
    allowed_sets = _allowed_sets(user) if (user and not is_platform) else None
    allowed = {"channels": set(allowed_sets[0]), "strategies": set(allowed_sets[1])} if allowed_sets else {"channels": set(), "strategies": set()}
    my_scope = iam.feature_scope_of(user) if (user and not is_platform) else None
    data["platform"] = {
        "is_platform": is_platform,
        "role": (user.get("role") or "") if is_platform else "",
        "role_label": (iam.PLATFORM_ROLES.get(user.get("role") or "", {}).get("label") or user.get("role") or "") if is_platform else "",
        "is_super_admin": bool(is_platform and user.get("role") == "super_admin"),
        "can_reveal_password": bool(is_platform and user.get("role") == "super_admin"),
        "can_manage_tenants": bool(is_platform and (user.get("role") == "super_admin" or iam.can(user, "manage.tenants"))),
        "can_manage_users": bool(user and iam.can(user, "manage.users")),
        "is_tenant_admin": bool(user and not is_platform and user.get("role") == "admin"),
        "restricted": my_scope is not None,
    }
    data["tenant"] = ({
        "id": tenant["id"], "name": tenant["name"], "code": tenant["code"],
        "status": tenant["status"], "status_label": tenant["status_label"],
        "expires_at": tenant["expires_at"], "plan": tenant["plan"],
        "usable": tenancy.tenant_usable(tenant), "features": feat,
        "allowed_channels": sorted(allowed["channels"]),
        "allowed_strategies": sorted(allowed["strategies"]),
        "restricted": my_scope is not None,
    } if tenant else None)
    data["feature_scope"] = my_scope
    return data


def _post_permission(path: str, body: dict) -> str:
    """Map a mutating API path to the RBAC action it requires.

    Deny-by-default: any route not listed here falls back to admin-only
    ``manage.settings``. Anonymous callers resolve to the read-only viewer role
    (iam.perm_set(None) == viewer perms), so every write below is rejected
    unless a logged-in user holds the matching permission.
    """
    b = body if isinstance(body, dict) else {}
    live = bool(b.get("live"))
    if path.startswith("/api/platform/"):
        if path == "/api/platform/settings":
            return "manage.platform.settings"
        if path == "/api/platform/password":
            return "change.own.password"
        if path == "/api/platform/users":
            action = str(b.get("action") or "")
            if action == "reveal_password":
                return "reveal.password"
            if action == "reset_password":
                return "reset.password"
            return "manage.tenants"
        if path == "/api/platform/staff":
            return "manage.platform.staff"
        if path in ("/api/platform/tenants", "/api/platform/accounts/assign"):
            return "manage.tenants"
        return "view.platform.data"
    if path.startswith("/api/iam/"):
        return "manage.users"
    if path.startswith("/api/resources") or path.startswith("/api/strategies"):
        return "manage.resources"
    if path.startswith("/api/quotas"):
        return "manage.quotas"
    if path.startswith("/api/platforms/"):
        if path.endswith("/adapter/plan") or path.endswith("/accounts/check"):
            return "run.dry"
        if path.endswith("/test"):
            return "manage.settings"
        if re.search(r"/accounts(?:/|$)", path):
            return "manage.resources"
        return "manage.settings"
    if path == "/api/config":
        return "manage.settings"
    if path.startswith("/api/safety/"):
        return "run.dry" if path.endswith("/evaluate") else "manage.guardrails"
    if path == "/api/signals/capi/live":
        return "request.live" if live else "run.dry"
    if path in ("/api/signals/capi/audit", "/api/creative/check", "/api/learning/review",
                "/api/quota/evaluate"):
        return "run.dry"
    if path.startswith("/api/signals/"):
        return "manage.resources"
    if path in ("/api/reports/sync", "/api/ads-archive/search"):
        return "request.live" if live else "run.dry"
    if path.startswith("/api/reports/"):
        return "run.dry"
    if path == "/api/targets" or path.startswith("/api/targets/"):
        return "manage.resources"
    if path == "/api/growth/plan":
        return "run.dry"
    if path.startswith("/api/rules"):
        if path.endswith("/run") or path.endswith("/rollback"):
            return "request.live" if live else "run.dry"
        return "create.rule"
    if path in ("/api/tasks", "/api/templates") or path.startswith("/api/templates/") or path.startswith("/api/assets/"):
        return "create.job"
    if path in ("/api/jobs/start", "/api/jobs/clear") or re.fullmatch(r"/api/jobs/\d+/(?:cancel|retry)", path):
        return "request.live" if live else "create.job"
    if path.startswith("/api/dramas"):
        return "manage.resources"
    if path in ("/api/form-to-task", "/api/preview"):
        return "run.dry"
    if path == "/api/notifications":
        return "view.overview"
    if path == "/api/run":
        return "request.live" if live else "run.dry"
    return "manage.settings"


def _summarize_run_file(f: Path) -> dict[str, Any]:
    """Lightweight summary of one JSONL ledger file (cached by mtime + size)."""
    st = f.stat()
    hit = _RUN_SUMMARY_CACHE.get(f.name)
    if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
        return dict(hit[2])
    failed = 0
    live = False
    tasks = 0
    started_at: str | None = None
    ended_at: str | None = None
    task_names: list[str] = []
    steps = 0
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if not isinstance(rec, dict):
            continue
        steps += 1
        at = rec.get("at")
        if at:
            if started_at is None:
                started_at = str(at)
            ended_at = str(at)
        status = str(rec.get("status") or "")
        if status and status != "ok":
            failed += 1
        step = str(rec.get("step") or "")
        if step in ("run_start", "run_end"):
            try:
                tasks = max(tasks, int(rec.get("tasks") or 0))
            except Exception:
                pass
            if step == "run_start":
                live = bool(rec.get("live"))
        elif step == "task_failed":
            err = str(rec.get("error") or "")
            name = err.split(":", 1)[0].strip() if ":" in err else ""
            if name and name not in task_names:
                task_names.append(name)
        if "/" in step:
            prefix = step.split("/", 1)[0]
            if prefix and prefix not in task_names:
                task_names.append(prefix)
    summary = {
        "name": f.name,
        "size": st.st_size,
        "steps": steps,
        "started_at": started_at,
        "ended_at": ended_at,
        "live": live,
        "tasks": tasks,
        "task_names": task_names,
        "failed": failed,
        "status": "failed" if failed else "ok",
    }
    _RUN_SUMMARY_CACHE[f.name] = (st.st_mtime, st.st_size, summary)
    return dict(summary)


def _platform_range(days: int) -> tuple[str | None, str | None]:
    if days <= 0:
        return None, None
    from datetime import date as _date, timedelta as _td
    today = _date.today()
    return (today - _td(days=days - 1)).isoformat(), today.isoformat()


def _kpi_block(rows: list[dict]) -> dict:
    spend = round(sum(float(r.get("spend") or 0) for r in rows), 2)
    impressions = int(sum(int(r.get("impressions") or 0) for r in rows))
    clicks = int(sum(int(r.get("clicks") or 0) for r in rows))
    conversions = round(sum(float(r.get("conversions") or 0) for r in rows), 2)
    revenue = round(sum(float(r.get("revenue") or 0) for r in rows), 2)
    dec = reports.decorate({"spend": spend, "impressions": impressions, "clicks": clicks,
                            "conversions": conversions, "revenue": revenue,
                            "reach": sum(int(r.get("reach") or 0) for r in rows)})
    return {"spend": spend, "impressions": impressions, "clicks": clicks,
            "conversions": conversions, "revenue": revenue, "rows": len(rows),
            "ctr": dec.get("ctr"), "cpc": dec.get("cpc"), "cpa": dec.get("cpa"),
            "roas": dec.get("roas")}


def _platform_overview(days: int) -> dict:
    """Cross-tenant analytics for the platform team (all customers, ranked by spend)."""
    days = max(0, min(365, int(days or 0)))
    since, until = _platform_range(days)
    rows = STORE.insights(since=since, until=until)
    tenants = tenancy.list_tenants(STORE)
    accounts = _platform_accounts_raw()
    user_rows = STORE._q("SELECT tenant_id, COUNT(*) AS n FROM users WHERE scope = 'customer' GROUP BY tenant_id")
    user_counts = {int(r["tenant_id"] or 0): int(r["n"]) for r in user_rows}
    acc_by_tenant: dict[int, int] = {}
    primary_tenant: dict[str, int] = {}
    for a in accounts:
        tid = int(a.get("tenant_id") or 0)
        acc_by_tenant[tid] = acc_by_tenant.get(tid, 0) + 1
        if a.get("primary"):
            primary_tenant[a["primary"]] = tid
    rows_by_tenant: dict[int, list[dict]] = {}
    channels_map: dict[str, dict] = {}
    trend_map: dict[str, dict] = {}
    for r in rows:
        tid = primary_tenant.get(str(r.get("account_id") or ""), 0)
        rows_by_tenant.setdefault(tid, []).append(r)
        pid = str(r.get("platform") or "facebook")
        cb = channels_map.setdefault(pid, {"spend": 0.0, "impressions": 0, "clicks": 0,
                                           "conversions": 0.0, "revenue": 0.0, "rows": 0})
        day = str(r.get("date") or "")
        tb = trend_map.setdefault(day, {"spend": 0.0, "impressions": 0, "clicks": 0,
                                        "conversions": 0.0, "revenue": 0.0})
        for key, src in (("spend", "spend"), ("impressions", "impressions"), ("clicks", "clicks"),
                         ("conversions", "conversions"), ("revenue", "revenue")):
            cb[key] += float(r.get(src) or 0)
            tb[key] += float(r.get(src) or 0)
        cb["rows"] += 1

    tenant_rows: list[dict] = []
    for t in tenants:
        rs = rows_by_tenant.get(int(t["id"]), [])
        feat = tenancy.features_summary(t["features"])
        dates = sorted({str(r.get("date")) for r in rs if r.get("date")})
        tenant_rows.append({
            "id": t["id"], "name": t["name"], "code": t["code"],
            "status": t["status"], "status_label": t["status_label"],
            "plan": t["plan"], "plan_label": tenancy.PLAN_LABELS.get(t["plan"], t["plan"] or "自定义"),
            "expires_at": t["expires_at"], "expired": t["expired"],
            "contact": t.get("contact") or "", "note": t.get("note") or "",
            "channels": feat["channels"], "strategies": feat["strategies"],
            "channel_labels": feat["channel_labels"], "strategy_labels": feat["strategy_labels"],
            "limits": feat["limits"], "created_at": t["created_at"], "updated_at": t["updated_at"],
            "user_count": user_counts.get(int(t["id"]), 0),
            "account_count": acc_by_tenant.get(int(t["id"]), 0),
            "last_date": dates[-1] if dates else "",
            **_kpi_block(rs),
        })
    tenant_rows.sort(key=lambda r: (-float(r.get("spend") or 0), int(r["id"])))
    ranking = sorted(tenant_rows, key=lambda r: (-float(r.get("spend") or 0), -float(r.get("conversions") or 0), int(r["id"])))[:12]
    unassigned_rows = rows_by_tenant.get(0, [])
    unassigned = {
        "name": "未分配账户 / 平台示例",
        "account_count": acc_by_tenant.get(0, 0),
        "user_count": user_counts.get(0, 0),
        "last_date": max([str(r.get("date")) for r in unassigned_rows], default=""),
        **_kpi_block(unassigned_rows),
    }
    channel_rows = []
    for pid, cb in channels_map.items():
        dec = reports.decorate(dict(cb))
        channel_rows.append({
            "id": pid, "label": tenancy.CHANNEL_LABELS.get(pid, pid),
            "spend": round(cb["spend"], 2), "impressions": int(cb["impressions"]),
            "clicks": int(cb["clicks"]), "conversions": round(cb["conversions"], 2),
            "revenue": round(cb["revenue"], 2), "rows": cb["rows"],
            "cpa": dec.get("cpa"), "roas": dec.get("roas"),
        })
    channel_rows.sort(key=lambda x: -float(x["spend"] or 0))
    trend = [{"date": d, "spend": round(b["spend"], 2), "impressions": int(b["impressions"]),
              "clicks": int(b["clicks"]), "conversions": round(b["conversions"], 2),
              "revenue": round(b["revenue"], 2)} for d, b in sorted(trend_map.items())]
    totals = _kpi_block(rows)
    return {
        "range": {"days": days, "since": since or "", "until": until or ""},
        "summary": {
            "tenants_total": len(tenants),
            "tenants_active": sum(1 for t in tenants if tenancy.tenant_usable(t)),
            "tenants_suspended": sum(1 for t in tenants if t["status"] == "suspended"),
            "users_total": sum(user_counts.values()),
            "accounts_total": len(accounts),
            "enabled_channels": len({c for t in tenants for c in t["features"]["channels"]}),
            **totals,
        },
        "tenants": tenant_rows,
        "ranking": [{"id": r["id"], "name": r["name"], "spend": r["spend"],
                     "impressions": r["impressions"], "clicks": r["clicks"],
                     "conversions": r["conversions"], "revenue": r["revenue"],
                     "cpa": r["cpa"], "roas": r["roas"], "status": r["status"],
                     "status_label": r["status_label"], "channels": r["channels"],
                     "user_count": r["user_count"], "account_count": r["account_count"]}
                    for r in ranking],
        "unassigned": unassigned,
        "channels": channel_rows,
        "trend": trend,
    }


def _tasks_path_for(user: dict | None) -> Path:
    if _is_platform_user(user):
        return _tasks_path()
    tid = _scope_tid(user)
    if tid is not None and tid > 0:
        p = ROOT / f"tasks.tenant{int(tid)}.json"
        return p if p.is_file() else EXAMPLE_TASKS_PATH
    return _tasks_path() if tid == 0 else EXAMPLE_TASKS_PATH


class ConsoleHandler(BaseHTTPRequestHandler):
    server_version = "OverdriveServer/1.0"
    sys_version = ""

    def version_string(self) -> str:
        return self.server_version

    def end_headers(self) -> None:
        # 基础安全响应头（无外部 CDN 依赖，保持同源）
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP_POLICY)
        super().end_headers()

    def log_message(self, fmt: str, *args: Any) -> None:
        sys.stderr.write("[console] " + (fmt % args) + "\n")

    def do_HEAD(self) -> None:
        """Minimal HEAD support for load-balancer / reverse-proxy health checks."""
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            body = (WEB / "index.html").read_bytes() if (WEB / "index.html").is_file() else b""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ---- helpers -------------------------------------------------
    def _client_ip(self) -> str:
        """Best-effort caller IP for throttling; falls back to 'local' for in-process tests."""
        forwarded = str(self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
        addr = getattr(self, "client_address", None)
        try:
            return str(addr[0]) if addr else "local"
        except (TypeError, IndexError):
            return "local"

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError) as exc:
            raise ConfigError("invalid Content-Length") from exc
        if length < 0:
            raise ConfigError("invalid Content-Length")
        if length > MAX_JSON_BODY:
            raise PayloadTooLarge(f"请求体过大（上限 {MAX_JSON_BODY // 1024 // 1024} MB）")
        if not length:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid JSON body: {exc}") from exc
        if not isinstance(value, dict):
            raise ConfigError("body must be a JSON object")
        return value

    def _upload_asset(self) -> None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError) as exc:
            raise ConfigError("invalid Content-Length") from exc
        if length <= 0:
            raise ConfigError("缺少文件内容")
        if length > MAX_UPLOAD:
            raise PayloadTooLarge(f"文件过大（上限 {MAX_UPLOAD // 1024 // 1024} MB）")
        raw_name = unquote(self.headers.get("X-Filename") or "upload.bin")
        safe = re.sub(r"[^\w.\-\u4e00-\u9fa5]", "_", Path(raw_name).name)[:120] or "upload.bin"
        ext = Path(safe).suffix.lower()
        kind = "video" if ext in VIDEO_EXT else "image"
        ASSET_DIR.mkdir(parents=True, exist_ok=True)
        stored_name = f"{uuid.uuid4().hex}_{safe}"
        path = ASSET_DIR / stored_name
        # Stream to disk in bounded chunks so a large upload never sits in memory whole.
        md5 = hashlib.md5()
        written = 0
        with path.open("wb") as fh:
            while written < length:
                chunk = self.rfile.read(min(UPLOAD_CHUNK, length - written))
                if not chunk:
                    break
                fh.write(chunk)
                md5.update(chunk)
                written += len(chunk)
        if written != length:
            try:
                path.unlink()
            except OSError:
                pass
            raise ConfigError("上传中断，文件不完整")
        md5_hex = md5.hexdigest()
        language = unquote(self.headers.get("X-Language") or "").strip()[:40]
        tags = unquote(self.headers.get("X-Tags") or "").strip()[:200]
        uploader = self._current_user()
        utid = _scope_tid(uploader)
        asset = STORE.add_asset(kind=kind, filename=safe, stored_name=stored_name, md5=md5_hex,
                                size=length, path=str(path), language=language, tags=tags,
                                tenant_id=utid if (utid is not None and utid > 0) else 0)
        STORE.audit("asset_upload", "asset", asset["id"], {"filename": safe, "md5": md5_hex, "size": length})
        _json_response(self, 200, {"asset": asset})

    def _static(self, path: str) -> None:
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        root = WEB.resolve()
        target = (WEB / rel).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            _json_response(self, 404, {"error": "not found"})
            return
        mime = {".html": "text/html", ".js": "text/javascript", ".css": "text/css",
                ".svg": "image/svg+xml"}.get(target.suffix, "application/octet-stream")
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    # ---- routes --------------------------------------------------
    def do_GET(self) -> None:
        STORE.set_audit_context(actor="", tenant_id=0)
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path.startswith("/api/"):
                self._api_get(path, parse_qs(parsed.query))
            else:
                self._static(path)
        except (ConfigError, ValueError) as exc:
            _json_response(self, 400, {"error": str(exc)})
        except PayloadTooLarge as exc:
            _json_response(self, 413, {"error": str(exc)})
        except PermissionError as exc:
            _json_response(self, 403, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001 – details go to the server log, not the client
            _internal_error(self, exc)

    def do_POST(self) -> None:
        STORE.set_audit_context(actor="", tenant_id=0)
        path = urlparse(self.path).path
        try:
            if path == "/api/assets/upload":
                uploader = self._current_user()
                _block_platform_ad_ops(uploader, path)
                iam.require(uploader, "create.job")
                self._upload_asset()
                return
            body = self._body()
            self._api_post(path, body)
        except PayloadTooLarge as exc:
            _json_response(self, 413, {"error": str(exc)})
        except PermissionError as exc:
            _json_response(self, 403, {"error": str(exc)})
        except (ConfigError, ValueError, OSError) as exc:
            _json_response(self, 400, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001 – details go to the server log, not the client
            _internal_error(self, exc)

    def _api_get(self, path: str, query: dict | None = None) -> None:
        settings = _settings()
        query = query or {}
        cur = self._current_user()
        # 匿名访客只允许身份探测 /api/iam/me：未登录不可读取任何业务 / 诊断数据（防抓包与信息暴露）
        if cur is None and path != "/api/iam/me":
            raise PermissionError("请先登录后再访问")
        _block_platform_ad_ops(cur, path)
        if path == "/api/config" and cur and not _is_platform_user(cur):
            raise PermissionError("仅平台管理员可查看实例配置")
        if path == "/api/audit":
            iam.require(cur, "view.platform.data")
        _enforce_entitlement(cur, path, query=query)
        if path == "/api/doctor":
            if cur and not _is_platform_user(cur):
                _json_response(self, 200, _tenant_doctor(settings, cur))
                return
            secrets = _read_vault()
            vault_ready = VAULT_PATH.is_file()
            token_ok = settings.access_token not in PLACEHOLDER_TOKENS
            account_ok = bool(settings.account_id)
            env_names = ["FB_ACCESS_TOKEN", "FB_APP_ID", "FB_APP_SECRET", "FB_API_BACKEND",
                         "FB_AD_ACCOUNT_ID", "FB_PAGE_ID", "FB_API_VERSION"]
            _json_response(self, 200, {
                "version": __version__,
                # 匿名访客只读演示：不回显服务器绝对路径 / Python 版本 / 环境变量名
                "python": sys.version.split()[0] if cur else "",
                "config_exists": _config_path().is_file(),
                "config_path": str(_config_path()) if cur else "config.json",
                "settings": settings.redacted(),
                "base_url": settings.base_url,
                "db_path": str(DB_PATH) if cur else "data/addesk.db",
                "vault": {"configured": vault_ready,
                          "scheme": vault.scheme(VAULT_PATH.read_text(encoding="utf-8").strip())
                          if vault_ready else "none",
                          "fields": sorted(secrets.keys()),
                          "token_from_vault": bool(secrets.get("access_token")),
                          "secret_from_vault": bool(secrets.get("app_secret"))},
                "credentials": {
                    "token_set": token_ok,
                    "token_placeholder": bool(settings.access_token) and not token_ok,
                    "app_id_set": bool(settings.app_id),
                    "app_secret_set": settings.app_secret not in PLACEHOLDER_TOKENS,
                    "account_set": account_ok,
                    "page_set": bool(settings.page_id),
                },
                "live_ready": bool(token_ok and account_ok),
                "env_overrides": [name for name in env_names if os.environ.get(name)] if cur else [],
                "storage": {
                    "db_exists": DB_PATH.is_file(),
                    "db_bytes": DB_PATH.stat().st_size if DB_PATH.is_file() else 0,
                    "assets": len(STORE.list_assets()),
                    "templates": len(STORE.list_templates()),
                    "rules": len(STORE.list_rules()),
                    "reports": len(STORE.insights()),
                    "tenants": int((STORE._q("SELECT COUNT(*) AS n FROM tenants") or [{"n": 0}])[0]["n"]),
                    "users": int((STORE._q("SELECT COUNT(*) AS n FROM users") or [{"n": 0}])[0]["n"]),
                    "audit": int((STORE._q("SELECT COUNT(*) AS n FROM audit") or [{"n": 0}])[0]["n"]),
                },
                "sdk_installed": sdk_available(),
                "mode": "dry-run by default",
            })
        elif path == "/api/notifications":
            raw_tid = _scope_tid(cur)
            tid = 0 if raw_tid is None else raw_tid
            if tid < 0:
                _json_response(self, 200, {"notifications": [], "unread": 0, "status": "all"})
                return
            status = _q1(query, "status", "all")
            if status not in ("all", "unread", "read"):
                raise ConfigError("status 只能是 all / unread / read")
            try:
                limit = max(1, min(100, int(_q1(query, "limit", "30") or 30)))
            except ValueError:
                limit = 30
            _json_response(self, 200, {
                "notifications": STORE.list_notifications(tid, limit=limit, status=status),
                "unread": STORE.unread_notification_count(tid),
                "status": status,
            })
        elif path == "/api/me":
            platform_data = _scope_platforms_payload(platform_hub.list_platforms(_platform_ctx()), cur)
            jobs = _scoped_jobs(cur, brief=True)
            by_status: dict[str, int] = {}
            for j in jobs:
                st = str(j.get("status") or "unknown")
                by_status[st] = by_status.get(st, 0) + 1
            ledger_dir = _ledger_dir(settings)
            ledger_files = sorted(ledger_dir.glob("*.jsonl")) if ledger_dir.is_dir() else []
            allowed_ledgers = _scoped_ledger_names(cur)
            if allowed_ledgers is not None:
                ledger_files = [f for f in ledger_files if f.name in allowed_ledgers]
            scope_tid = _scope_tid(cur)
            acc_scope = _scoped_account_ids(cur)
            insight_rows = STORE.insights()
            if acc_scope is not None:
                insight_rows = [r for r in insight_rows if str(r.get("account_id") or "") in acc_scope]
            rules_list = STORE.list_rules(tenant_id=scope_tid)
            assets = STORE.list_assets(tenant_id=scope_tid)
            secrets_vault = _read_vault() if _is_platform_user(cur) else {}
            vault_ready = VAULT_PATH.is_file() if _is_platform_user(cur) else False
            _json_response(self, 200, {
                "version": __version__,
                "mode": "local",
                # 匿名访客不回显服务器绝对路径
                "data_dir": str(DATA_DIR) if cur else "data",
                "db_path": str(DB_PATH) if cur else "data/addesk.db",
                "db_bytes": DB_PATH.stat().st_size if DB_PATH.is_file() else 0,
                "ledger_dir": str(ledger_dir) if cur else "runs",
                "web_dir": str(WEB) if cur else "web",
                "vault": {
                    "configured": vault_ready,
                    "scheme": vault.scheme(VAULT_PATH.read_text(encoding="utf-8").strip())
                    if vault_ready else "none",
                    "secrets": len(secrets_vault),
                },
                "usage": {
                    "jobs": {
                        "total": len(jobs),
                        "success": by_status.get("success", 0),
                        "failed": by_status.get("failed", 0),
                        "running": by_status.get("waiting", 0) + by_status.get("publishing", 0),
                        "cancelled": by_status.get("cancelled", 0),
                    },
                    "ledgers": len(ledger_files),
                    "latest_ledger": ledger_files[-1].name if ledger_files else "",
                    "assets": len(assets),
                    "asset_bytes": sum(int(a.get("size") or 0) for a in assets),
                    "insights": len(insight_rows),
                    "rules": {
                        "total": len(rules_list),
                        "enabled": sum(1 for r in rules_list if r.get("enabled")),
                    },
                    "templates": len(STORE.list_templates(tenant_id=scope_tid)),
                },
                "platforms": platform_data["summary"],
            })
        elif path == "/api/platforms":
            _json_response(self, 200, _scope_platforms_payload(platform_hub.list_platforms(_platform_ctx()), cur))
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)/adapter", path)):
            _json_response(self, 200, adapters.public_schema(m.group(1)))
        elif path.startswith("/api/platforms/"):
            pid = path[len("/api/platforms/"):]
            if "/" in pid or not pid:
                _json_response(self, 404, {"error": "unknown endpoint"})
                return
            _json_response(self, 200, _filter_platform_state(platform_hub.get_platform(_platform_ctx(), pid), cur))
        elif path == "/api/meta":
            _json_response(self, 200, meta.all_meta())
        elif path == "/api/meta/audiences":
            # 只读：按广告账户列出自定义受众 / 相似受众（需显式 live=1，不修改任何数据）
            if _q1(query, "live") not in ("1", "true"):
                raise ConfigError("受众列表需要实时读取 Meta（只读），请传入 live=1")
            if settings.access_token in PLACEHOLDER_TOKENS:
                raise ConfigError("尚未配置 Meta 访问令牌：请先在「渠道接入 → Meta Ads」或「设置」中保存访问令牌")
            account_id = _q1(query, "account_id").strip()
            if account_id.isdigit():
                account_id = "act_" + account_id
            if not re.fullmatch(r"act_[0-9]+", account_id):
                raise ConfigError("请先选择或填写广告账户（act_ 开头）")
            try:
                rows = make_client(settings, live=True).get_custom_audiences(account_id)
            except GraphAPIError as exc:
                _json_response(self, 400, {"error": f"Meta 返回错误：{exc}"})
                return
            audiences = []
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                status = row.get("delivery_status")
                if isinstance(status, dict):
                    status = status.get("description") or status.get("code")
                lower = row.get("approximate_count_lower_bound")
                upper = row.get("approximate_count_upper_bound")
                count = None
                try:
                    if upper is not None and int(upper) >= 0:
                        count = int(upper)
                    elif lower is not None and int(lower) >= 0:
                        count = int(lower)
                except (TypeError, ValueError):
                    count = None
                audiences.append({
                    "id": str(row.get("id") or ""),
                    "name": str(row.get("name") or ""),
                    "subtype": str(row.get("subtype") or ""),
                    "description": str(row.get("description") or ""),
                    "delivery_status": str(status or ""),
                    "count": count,
                })
            _json_response(self, 200, {"account_id": account_id, "audiences": audiences,
                                       "source": "meta_graph", "readonly": True})
        elif path == "/api/meta/targeting-search":
            class_ = _q1(query, "class").strip()
            if class_ not in ("interests", "behaviors"):
                raise ConfigError("class 只能是 interests 或 behaviors")
            q = _q1(query, "q").strip()
            if not q:
                raise ConfigError("请输入搜索关键词")
            if _q1(query, "live") not in ("1", "true"):
                raise ConfigError("细分定位搜索需要实时读取 Meta（只读），请传入 live=1")
            if settings.access_token in PLACEHOLDER_TOKENS:
                raise ConfigError("尚未配置 Meta 访问令牌：请先在「渠道接入 → Meta Ads」或「设置」中保存访问令牌")
            try:
                raw = make_client(settings, live=True).targeting_search(class_, q, limit=20)
            except GraphAPIError as exc:
                _json_response(self, 400, {"error": f"Meta 返回错误：{exc}"})
                return
            results = []
            for row in (raw.get("data") if isinstance(raw, dict) else []) or []:
                if not isinstance(row, dict):
                    continue
                results.append({
                    "id": str(row.get("id") or ""),
                    "name": str(row.get("name") or ""),
                    "path": [str(x) for x in (row.get("path") or [])],
                    "audience_size_lower_bound": row.get("audience_size_lower_bound"),
                    "audience_size_upper_bound": row.get("audience_size_upper_bound"),
                })
            _json_response(self, 200, {"class": class_, "query": q, "results": results,
                                       "source": "meta_graph", "readonly": True})
        elif path == "/api/locales":
            keyword = _q1(query, "q").lower()
            rows = meta.LOCALES_FALLBACK
            if keyword:
                rows = [r for r in rows if keyword in r["name"].lower() or keyword in r["key"]]
            _json_response(self, 200, {"source": "builtin", "locales": rows[:50]})
        elif path == "/api/assets":
            _json_response(self, 200, {"assets": STORE.list_assets(tenant_id=_scope_tid(cur))})
        elif path == "/api/templates":
            _json_response(self, 200, {"templates": STORE.list_templates(tenant_id=_scope_tid(cur))})
        elif path == "/api/resources":
            kind = _q1(query, "kind") or None
            _json_response(self, 200, {
                "resources": STORE.list_resources(kind=kind, tenant_id=_scope_tid(cur)),
                "kinds": resource_hub.KIND_LABELS,
            })
        elif path == "/api/strategies":
            _json_response(self, 200, {"strategies": STORE.list_strategies(tenant_id=_scope_tid(cur))})
        elif path == "/api/quotas":
            _json_response(self, 200, {
                "quotas": STORE.list_quotas(),
                "usage_month": datetime.now().strftime("%Y-%m"),
            })
        elif path == "/api/iam/users":
            # Authenticated customer users need manage.users (tenant admin) to list
            # accounts; anonymous preview (cur=None) keeps the legacy empty listing.
            if cur and not _is_platform_user(cur):
                iam.require(cur, "manage.users")
            tid = _scope_tid(cur)
            if tid is None:
                users = iam.list_users(STORE)
            elif tid > 0:
                users = iam.list_users(STORE, scope="customer", tenant_id=tid)
            else:
                users = []
            _json_response(self, 200, {"users": users, "sub_user_roles": list(SUB_USER_ROLES)})
        elif path == "/api/iam/roles":
            _json_response(self, 200, {"roles": iam.ROLES, "sub_user_roles": list(SUB_USER_ROLES)})
        elif path == "/api/iam/me":
            _json_response(self, 200, _iam_payload(self, cur))
        elif path == "/api/dramas":
            d_tid = _scope_tid(cur)
            dramas_list = STORE.list_dramas(tenant_id=d_tid)
            summary = reports.summarize(
                STORE, since=_q1(query, "since") or None, until=_q1(query, "until") or None,
                group_by="project", account_ids=_scoped_account_ids(cur))
            by_key = {str(r.get("key") or ""): r for r in (summary.get("rows") or [])}
            names = {str(d.get("name") or "") for d in dramas_list}
            metric_keys = ("spend", "impressions", "clicks", "conversions", "revenue", "ctr", "cpa", "roas")
            for d in dramas_list:
                hit = by_key.get(str(d.get("name") or ""))
                d["metrics"] = ({k: hit.get(k) for k in metric_keys} if hit else None)
            unlinked = [r for k, r in by_key.items() if k and k not in names]
            _json_response(self, 200, {
                "dramas": dramas_list,
                "unlinked": unlinked,
                "statuses": [{"value": s, "label": {"active": "投放中", "paused": "已暂停", "archived": "已归档"}[s]}
                             for s in _DRAMA_STATUSES],
                "note": "剧目投放汇总与报表「项目」维度同口径：系列/广告名称里的 #剧名 标记自动归集；"
                        "未建档的 # 标记列在下方可一键建为剧目；无数据时显示「暂无数据」而非 0。",
            })
        elif path == "/api/reports/schedules/download":
            snap_name = _q1(query, "file")
            if not re.fullmatch(r"t\d+-s\d+-\d{8}-\d{6}\.csv", snap_name):
                raise ConfigError("文件名不合法")
            snap_tid = _scope_tid(cur)
            if snap_tid is not None and not snap_name.startswith(f"t{int(snap_tid)}-"):
                raise PermissionError("无权下载该报表快照")
            snap_path = _reports_dir(settings) / snap_name
            if not snap_path.is_file():
                _json_response(self, 404, {"error": "快照不存在或已被清理"})
                return
            _text_response(self, 200, snap_path.read_text(encoding="utf-8"),
                           "text/csv; charset=utf-8", snap_name)
        elif path == "/api/reports/schedules":
            sched_tid = _scope_tid(cur)
            _json_response(self, 200, {
                "schedules": STORE.list_report_schedules(tenant_id=sched_tid),
                "snapshots": _list_report_snapshots(settings, sched_tid),
                "cadences": list(STORE.REPORT_SCHEDULE_CADENCES),
                "group_by": list(STORE.REPORT_SCHEDULE_GROUP_BY),
            })
        elif path == "/api/reports/filters":
            filters = reports.filter_options(STORE, account_ids=_scoped_account_ids(cur))
            allowed_sets = _allowed_sets(cur)
            if allowed_sets is not None:
                filters["platforms"] = [p for p in filters["platforms"] if p["value"] in allowed_sets[0]]
            _json_response(self, 200, filters)
        elif path == "/api/reports/summary":
            group_by = _q1(query, "group_by", "date")
            if group_by not in ("date", "campaign", "account", "project", "optimizer", "department"):
                raise ConfigError("group_by 只能是 date / campaign / account / project / optimizer / department")
            data = reports.summarize(
                STORE, since=_q1(query, "since") or None, until=_q1(query, "until") or None,
                group_by=group_by, account_id=_q1(query, "account_id") or None,
                entity_id=_q1(query, "entity_id") or None,
                platform=_q1(query, "platform") or None,
                account_ids=_scoped_account_ids(cur),
            )
            _json_response(self, 200, data)
        elif path == "/api/reports/export":
            group_by = _q1(query, "group_by", "date")
            data = reports.summarize(
                STORE, since=_q1(query, "since") or None, until=_q1(query, "until") or None,
                group_by=group_by, account_id=_q1(query, "account_id") or None,
                entity_id=_q1(query, "entity_id") or None,
                platform=_q1(query, "platform") or None,
                account_ids=_scoped_account_ids(cur),
            )
            _text_response(self, 200, reports.csv_lines(data["rows"]), "text/csv; charset=utf-8",
                           f"report_{group_by}.csv")
        elif path == "/api/reports/trend":
            try:
                days = int(_q1(query, "days", "14") or 14)
            except ValueError:
                days = 14
            _json_response(self, 200, reports.trend(
                STORE, account_id=_q1(query, "account_id") or "",
                entity_id=_q1(query, "entity_id") or "", level=_q1(query, "level") or "",
                platform=_q1(query, "platform") or "", days=days,
                account_ids=_scoped_account_ids(cur)))
        elif path == "/api/safety/config":
            raw_key = _q1(query, "key", "default")
            key = _tenant_key(cur, raw_key)
            saved = STORE.get_safety_config(key) or {}
            all_items = STORE.list_safety_configs()
            if not _is_platform_user(cur):
                prefix = f"t{max(_scope_tid(cur) or 0, 0)}:"
                all_items = [x for x in all_items if str(x.get("key") or "").startswith(prefix)]
            _json_response(self, 200, {"key": raw_key, "config": saved.get("config") or {},
                                       "all": all_items,
                                       "updated_at": saved.get("updated_at")})
        elif path == "/api/safety/status":
            key = _tenant_key(cur, _q1(query, "key", "default"))
            saved = STORE.get_safety_config(key) or {}
            cfg = dict(saved.get("config") or {})
            if _q1(query, "account_id"):
                cfg["account_id"] = _q1(query, "account_id")
            _json_response(self, 200, safety.evaluate(STORE, cfg,
                                                      account_ids=_scoped_account_ids(cur)))
        elif path == "/api/creative/groups":
            threshold_raw = _q1(query, "threshold", "0.55")
            try:
                threshold = float(threshold_raw)
            except ValueError:
                threshold = 0.55
            _json_response(self, 200, creative.check(creative.items_from_assets(STORE, tenant_id=_scope_tid(cur)),
                                                     threshold=threshold))
        elif path == "/api/creative/labels":
            result = creative.check(creative.items_from_assets(STORE, tenant_id=_scope_tid(cur)))
            _json_response(self, 200, {**creative.label_check(result),
                                       "groups": result["groups"]})
        elif path == "/api/status/translate":
            _json_response(self, 200, adapters.translate_status(
                _q1(query, "platform", "tiktok"), _q1(query, "status")))
        elif path == "/api/ads-archive":
            if str((query.get("live") or [""])[0]).lower() not in ("1", "true", "yes"):
                _json_response(self, 200, {
                    "available": False, "dry_run": True, "data": None,
                    "reason": "Ad Library 是只读外部查询；请显式勾选 live 后再搜索",
                })
                return
            require_live_credentials(settings)
            q = _q1(query, "q", "").strip()
            if not q:
                raise ConfigError("请填写搜索关键词")
            params = {"q": q, "search_type": _q1(query, "search_type", "ALL"),
                      "limit": min(50, max(1, int(_q1(query, "limit", "10") or 10))),
                      "fields": "id,page_name,ad_creative_link_titles,ad_creative_link_descriptions,"
                                "ad_creative_bodies,ad_delivery_start_time,ad_delivery_stop_time,currency"}
            client = make_client(settings, live=True)
            _json_response(self, 200, {"available": True, "dry_run": False,
                                       "data": client.search_ads_archive(params)})
        elif path == "/api/signals/config":
            raw_key = _q1(query, "key", "capi")
            key = _tenant_key(cur, raw_key)
            saved = STORE.get_signal_config(key) or {}
            _json_response(self, 200, {"key": raw_key, "config": saved.get("config") or {},
                                       "updated_at": saved.get("updated_at")})
        elif path == "/api/signals/fatigue":
            try:
                days = int(_q1(query, "days", "14") or 14)
            except ValueError:
                days = 14
            _json_response(self, 200, fatigue.analyze(
                STORE, account_id=_q1(query, "account_id") or "", days=days,
                level=_q1(query, "level") or None, platform=_q1(query, "platform") or None,
                account_ids=_scoped_account_ids(cur)))
        elif path == "/api/targets":
            account_id = _q1(query, "account_id", "")
            visible_goal = _is_platform_user(cur) or (account_id and _account_visible(cur, account_id))
            row = (STORE.get_goal(account_id) or {}) if visible_goal else {}
            cfg = row.get("config") or {}
            all_goals = STORE.list_goals()
            if not _is_platform_user(cur):
                all_goals = [g for g in all_goals if _account_visible(cur, str(g.get("account_id") or ""))]
            _json_response(self, 200, {
                "account_id": account_id, "config": cfg, "derived": target_hub.derive(cfg),
                "all": all_goals, "updated_at": row.get("updated_at"),
            })
        elif path == "/api/targets/templates":
            aid = _q1(query, "account_id", "")
            cfg = (STORE.get_goal(aid) or {}).get("config") if (_is_platform_user(cur) or (aid and _account_visible(cur, aid))) else {}
            derived = target_hub.derive(cfg)
            _json_response(self, 200, {"templates": target_hub.templates(derived), "derived": derived})
        elif path == "/api/growth/templates":
            _json_response(self, 200, {"templates": growth.templates()})
        elif path == "/api/rules":
            _json_response(self, 200, {"rules": STORE.list_rules(tenant_id=_scope_tid(cur))})
        elif path == "/api/rules/runs":
            raw_rule = _q1(query, "rule_id")
            rule_id = int(raw_rule) if raw_rule.isdigit() else None
            if rule_id is not None:
                rule = STORE.get_rule(rule_id)
                if not rule or not _tenant_row_visible(cur, rule):
                    raise PermissionError("无权查看该规则")
                runs = STORE.list_rule_runs(rule_id=rule_id)
            else:
                runs = STORE.list_rule_runs(limit=100)
                if not _is_platform_user(cur):
                    ids = {int(r["id"]) for r in STORE.list_rules(tenant_id=_scope_tid(cur))}
                    runs = [x for x in runs if int(x.get("rule_id") or 0) in ids]
            _json_response(self, 200, {"runs": runs})
        elif path == "/api/audit":
            raw_limit = _q1(query, "limit", "300")
            try:
                limit = max(1, min(1000, int(raw_limit)))
            except ValueError:
                limit = 300
            raw_tid = _q1(query, "tenant_id")
            aud_tid: int | None = None
            if raw_tid != "":
                if not str(raw_tid).isdigit():
                    raise ConfigError("tenant_id 必须为数字（0 表示平台级记录）")
                aud_tid = int(raw_tid)
            rows = STORE.list_audit(limit, aud_tid)
            counts = {int(x.get("tenant_id") or 0): int(x.get("n") or 0) for x in STORE.audit_tenant_counts()}
            tenants = []
            for t in tenancy.list_tenants(STORE):
                users_n = STORE._q("SELECT COUNT(*) AS n FROM users WHERE scope = 'customer' AND tenant_id = ?",
                                   (int(t["id"]),))
                tenants.append({
                    "id": t["id"], "name": t["name"], "code": t["code"],
                    "status": t["status"], "status_label": t["status_label"],
                    "expired": bool(t.get("expired")),
                    "user_count": int(users_n[0]["n"]) if users_n else 0,
                    "audit_count": counts.get(int(t["id"]), 0),
                })
            _json_response(self, 200, {
                "audit": rows, "count": len(rows), "limit": limit,
                "tenant_id": aud_tid,
                "tenants": tenants,
                "platform_count": counts.get(0, 0),
                "total_count": sum(counts.values()),
            })
        elif path == "/api/jobs":
            _json_response(self, 200, {"jobs": _scoped_jobs(cur, brief=True)})
        elif path.startswith("/api/jobs/"):
            raw_id = path[len("/api/jobs/"):]
            if not raw_id.isdigit():
                _json_response(self, 400, {"error": "invalid job id"})
                return
            job = JOBS.get(int(raw_id))
            if not job:
                _json_response(self, 404, {"error": "job not found"})
                return
            if not _job_visible(cur, job):
                raise PermissionError("无权查看该任务")
            _json_response(self, 200, job)
        elif path == "/api/tasks":
            p = _tasks_path_for(cur)
            doc = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
            _json_response(self, 200, {
                "path": "演示模板" if p == EXAMPLE_TASKS_PATH else "客户任务文件",
                "is_example": p == EXAMPLE_TASKS_PATH,
                "document": _tasks_visible_to(cur, doc),
            })
        elif path == "/api/runs":
            out = []
            ledger = _ledger_dir(settings)
            allowed_names = _scoped_ledger_names(cur)
            if ledger.is_dir():
                for f in sorted(ledger.glob("*.jsonl"), reverse=True):
                    if allowed_names is not None and f.name not in allowed_names:
                        continue
                    try:
                        out.append(_summarize_run_file(f))
                    except OSError:
                        continue
            _json_response(self, 200, {"directory": "" if allowed_names is not None else str(ledger), "runs": out})
        elif path.startswith("/api/runs/"):
            name = path[len("/api/runs/"):]
            if "/" in name or ".." in name or not name.endswith(".jsonl"):
                _json_response(self, 400, {"error": "invalid run name"})
                return
            ledger = _ledger_dir(settings)
            f = ledger / name
            allowed_names = _scoped_ledger_names(cur)
            if allowed_names is not None and name not in allowed_names:
                raise PermissionError("无权查看该运行记录")
            if not f.is_file():
                _json_response(self, 404, {"error": "run not found"})
                return
            records = [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
            _json_response(self, 200, {"name": name, "records": records})
        elif path == "/api/platform/catalog":
            iam.require(cur, "view.platform.data")
            _json_response(self, 200, {
                "channels": tenancy.CHANNELS,
                "strategies": tenancy.STRATEGIES,
                "plans": tenancy.PLANS,
                "statuses": tenancy.TENANT_STATUS,
                "platform_roles": iam.PLATFORM_ROLE_OPTIONS,
                "customer_roles": iam.ROLE_OPTIONS,
            })
        elif path == "/api/platform/overview":
            iam.require(cur, "view.platform.data")
            try:
                days = int(_q1(query, "days", "30") or 30)
            except ValueError:
                days = 30
            _json_response(self, 200, _platform_overview(days))
        elif path == "/api/platform/tenants":
            iam.require(cur, "manage.tenants")
            _json_response(self, 200, {"tenants": _platform_overview(0)["tenants"]})
        elif path == "/api/platform/settings":
            iam.require(cur, "manage.tenants")
            tenant_rows = tenancy.list_tenants(STORE)
            active = sum(1 for t in tenant_rows if t.get("status") == "active" and not t.get("expired"))
            scope_rows = STORE._q("SELECT scope, COUNT(*) AS n FROM users GROUP BY scope")
            scope_counts = {str(r.get("scope") or "customer"): int(r.get("n") or 0) for r in scope_rows}
            audit_rows = STORE._q("SELECT COUNT(*) AS n FROM audit")
            info = {
                "version": __version__,
                "tenants_total": len(tenant_rows),
                "tenants_active": active,
                "tenants_suspended": len(tenant_rows) - active,
                "platform_users": scope_counts.get("platform", 0),
                "customer_users": scope_counts.get("customer", 0),
                "channels_total": len(tenancy.CHANNELS),
                "strategies_total": len(tenancy.STRATEGIES),
                "plans_total": len(tenancy.PLANS),
                "db_bytes": DB_PATH.stat().st_size if DB_PATH.is_file() else 0,
                "audit_count": int(audit_rows[0]["n"]) if audit_rows else 0,
            }
            _json_response(self, 200, {"settings": tenancy.get_platform_settings(STORE), "info": info})
        elif path == "/api/platform/users":
            iam.require(cur, "manage.tenants")
            raw_tid = _q1(query, "tenant_id")
            if raw_tid:
                if not raw_tid.isdigit():
                    raise ConfigError("tenant_id 必须为数字")
                tenant = tenancy.get_tenant(STORE, int(raw_tid))
                if not tenant:
                    raise ConfigError("客户不存在")
                users = iam.list_users(STORE, scope="customer", tenant_id=tenant["id"])
                _json_response(self, 200, {
                    "tenant": {**tenant, "features": tenancy.features_summary(tenant["features"]),
                               "plan_label": tenancy.PLAN_LABELS.get(tenant["plan"], tenant["plan"] or "自定义")},
                    "users": users,
                    "roles": iam.ROLE_OPTIONS,
                })
            else:
                # 平台后台「用户管理」：跨客户全部客户用户 + 客户清单（供筛选 / 新建归属）
                tenants = tenancy.list_tenants(STORE)
                tmap = {int(t["id"]): t for t in tenants}
                users = iam.list_users(STORE, scope="customer")
                for u in users:
                    t = tmap.get(int(u.get("tenant_id") or 0))
                    u["tenant_name"] = t["name"] if t else "未分配客户"
                    u["tenant_status"] = t["status"] if t else ""
                    u["tenant_status_label"] = (t["status_label"] if t else "未分配")
                    u["tenant_expired"] = bool(t.get("expired")) if t else False
                _json_response(self, 200, {
                    "users": users,
                    "tenants": [{"id": t["id"], "name": t["name"], "code": t["code"],
                                 "status": t["status"], "status_label": t["status_label"],
                                 "expired": bool(t.get("expired"))} for t in tenants],
                    "roles": iam.ROLE_OPTIONS,
                })
        elif path == "/api/platform/staff":
            iam.require(cur, "manage.platform.staff")
            _json_response(self, 200, {
                "staff": iam.list_users(STORE, scope="platform"),
                "roles": iam.PLATFORM_ROLE_OPTIONS,
            })
        elif path == "/api/platform/accounts":
            iam.require(cur, "manage.tenants")
            _json_response(self, 200, {"accounts": _platform_accounts_raw()})
        else:
            _json_response(self, 404, {"error": "unknown endpoint"})

    def _current_user(self) -> dict | None:
        u = iam.user_for_token(STORE, self.headers.get("X-Session"))
        # 记录本次请求的操作人与所属客户：客户及其子用户的操作自动归入客户审计；平台账号的定向操作按目标归户
        STORE.set_audit_context(
            actor=str((u or {}).get("username") or ""),
            tenant_id=int((u or {}).get("tenant_id") or 0) if (u and not _is_platform_user(u)) else 0)
        return u

    def _owner(self) -> str:
        u = self._current_user()
        return str(u.get("username") or "") if u else ""

    # ---- platform console (tenant / customer user / team management) ----
    def _handle_platform_post(self, path: str, body: dict, cur: dict | None) -> None:
        action = str(body.get("action") or "").strip()
        if path == "/api/platform/password":
            if not _is_platform_user(cur):
                raise PermissionError("仅平台账号可在此修改密码")
            iam.change_password(
                STORE, int((cur or {}).get("id") or 0),
                str(body.get("old_password") or ""), str(body.get("new_password") or ""),
                keep_token=self.headers.get("X-Session"))
            _json_response(self, 200, {"ok": True, "message": "密码已修改，其他登录会话已失效"})
            return
        if path == "/api/platform/settings":
            act = action or "save"
            if act == "reset":
                cfg = tenancy.reset_platform_settings(STORE)
            elif act == "save":
                raw = body.get("settings") if isinstance(body.get("settings"), dict) else body
                cfg = tenancy.save_platform_settings(STORE, raw)
            else:
                raise ConfigError(f"未知的 action：{act}")
            _json_response(self, 200, {"settings": cfg, "saved": True})
            return
        if path == "/api/platform/tenants":
            if action in ("", "create"):
                tenant = tenancy.create_tenant(
                    STORE, name=str(body.get("name") or ""), code=str(body.get("code") or ""),
                    contact=str(body.get("contact") or ""), note=str(body.get("note") or ""),
                    plan=str(body.get("plan") or "custom"), features=body.get("features"),
                    expires_at=str(body.get("expires_at") or ""))
                _json_response(self, 200, {"tenant": {**tenant, "features": tenancy.features_summary(tenant["features"])}})
            elif action == "update":
                tid = int(body.get("id") or 0)
                if not tid:
                    raise ConfigError("需要客户 id")
                updates = {k: body[k] for k in ("name", "contact", "note", "status", "plan", "features", "expires_at") if k in body}
                tenant = tenancy.update_tenant(STORE, tid, **updates)
                _json_response(self, 200, {"tenant": {**tenant, "features": tenancy.features_summary(tenant["features"])}})
            elif action == "delete":
                tid = int(body.get("id") or 0)
                if not tid:
                    raise ConfigError("需要客户 id")
                tenancy.delete_tenant(STORE, tid)
                _json_response(self, 200, {"deleted": True})
            else:
                raise ConfigError(f"未知的 action：{action}")
            return
        if path == "/api/platform/users":
            if action in ("", "create"):
                raw_tid = body.get("tenant_id")
                if not str(raw_tid or "").isdigit():
                    raise ConfigError("需要 tenant_id（归属客户）")
                tenant = tenancy.get_tenant(STORE, int(raw_tid))
                if not tenant:
                    raise ConfigError("客户不存在")
                _user_limit_ok(tenant)
                created = iam.create_user(
                    STORE, username=str(body.get("username") or ""),
                    password=str(body.get("password") or ""),
                    role=str(body.get("role") or "viewer"),
                    display_name=str(body.get("display_name") or ""),
                    tenant_id=tenant["id"], scope="customer")
                _json_response(self, 200, {"user": created, "tenant_id": tenant["id"]})
            elif action == "update":
                uid = int(body.get("id") or 0)
                target = iam.get_user(STORE, uid)
                if not target or target.get("scope") != "customer":
                    raise ConfigError("客户用户不存在")
                if body.get("tenant_id") is not None and int(body.get("tenant_id") or 0) != int(target.get("tenant_id") or 0):
                    raise ConfigError("不能跨客户移动用户")
                updated = iam.update_user(
                    STORE, uid, role=body.get("role"),
                    active=None if body.get("active") is None else bool(body.get("active")),
                    display_name=body.get("display_name"))
                _json_response(self, 200, {"user": updated})
            elif action == "delete":
                uid = int(body.get("id") or 0)
                target = iam.get_user(STORE, uid)
                if not target or target.get("scope") != "customer":
                    raise ConfigError("客户用户不存在")
                iam.delete_user(STORE, uid)
                _json_response(self, 200, {"deleted": True})
            elif action == "reset_password":
                uid = int(body.get("id") or 0)
                target = iam.get_user(STORE, uid)
                if not target or target.get("scope") != "customer":
                    raise ConfigError("客户用户不存在")
                user, pwd = iam.reset_password(STORE, uid, body.get("password") or None)
                _json_response(self, 200, {"user": user, "password": pwd})
            elif action == "reveal_password":
                # Only super_admin passes the RBAC gate (perm reveal.password); audited below.
                uid = int(body.get("id") or 0)
                target = iam.get_user(STORE, uid)
                if not target or target.get("scope") != "customer":
                    raise ConfigError("客户用户不存在")
                pwd = iam.reveal_password(STORE, uid)
                STORE.audit("platform_password_reveal", "user", uid,
                            {"by": (cur or {}).get("username", ""), "target": target.get("username", ""),
                             "tenant_id": target.get("tenant_id") or 0})
                _json_response(self, 200, {"user_id": uid, "username": target.get("username"),
                                           "password": pwd})
            else:
                raise ConfigError(f"未知的 action：{action}")
            return
        if path == "/api/platform/staff":
            me_id = int((cur or {}).get("id") or 0)
            if action in ("", "create"):
                created = iam.create_user(
                    STORE, username=str(body.get("username") or ""),
                    password=str(body.get("password") or ""),
                    role=str(body.get("role") or "platform_op"),
                    display_name=str(body.get("display_name") or ""),
                    tenant_id=0, scope="platform")
                _json_response(self, 200, {"staff": created})
            elif action == "update":
                uid = int(body.get("id") or 0)
                target = iam.get_user(STORE, uid)
                if not target or target.get("scope") != "platform":
                    raise ConfigError("平台成员不存在")
                role = body.get("role")
                active = None if body.get("active") is None else bool(body.get("active"))
                losing_super = target.get("role") == "super_admin" and (
                    (role is not None and role != "super_admin") or active is False)
                if losing_super:
                    if uid == me_id:
                        raise ConfigError("不能停用或降级当前登录的超级管理员")
                    rows = STORE._q("SELECT COUNT(*) AS n FROM users WHERE scope='platform' "
                                    "AND role='super_admin' AND active=1 AND id != ?", (uid,))
                    if rows and int(rows[0]["n"]) < 1:
                        raise ConfigError("至少保留一名启用的超级管理员")
                updated = iam.update_user(STORE, uid, role=role, active=active,
                                          display_name=body.get("display_name"))
                _json_response(self, 200, {"staff": updated})
            elif action == "delete":
                uid = int(body.get("id") or 0)
                target = iam.get_user(STORE, uid)
                if not target or target.get("scope") != "platform":
                    raise ConfigError("平台成员不存在")
                if uid == me_id:
                    raise ConfigError("不能删除当前登录的账号")
                if target.get("role") == "super_admin":
                    rows = STORE._q("SELECT COUNT(*) AS n FROM users WHERE scope='platform' "
                                    "AND role='super_admin' AND active=1 AND id != ?", (uid,))
                    if rows and int(rows[0]["n"]) < 1:
                        raise ConfigError("至少保留一名启用的超级管理员")
                iam.delete_user(STORE, uid)
                _json_response(self, 200, {"deleted": True})
            elif action == "reset_password":
                uid = int(body.get("id") or 0)
                target = iam.get_user(STORE, uid)
                if not target or target.get("scope") != "platform":
                    raise ConfigError("平台成员不存在")
                user, pwd = iam.reset_password(STORE, uid, body.get("password") or None)
                _json_response(self, 200, {"staff": user, "password": pwd})
            else:
                raise ConfigError(f"未知的 action：{action}")
            return
        if path == "/api/platform/accounts/assign":
            pid = str(body.get("platform") or "").strip()
            rid = str(body.get("account_id") or body.get("record_id") or "").strip()
            raw_tid = int(body.get("tenant_id") or 0)
            if pid not in _FIRST_ACCOUNT_FIELD or not rid:
                raise ConfigError("需要 platform 与 account_id（账户记录 ID）")
            if raw_tid and not tenancy.get_tenant(STORE, raw_tid):
                raise ConfigError("客户不存在")
            ctx = _platform_ctx()
            data = platform_hub._load_store(ctx)
            entry = (data.get("platforms") or {}).get(pid) or {}
            accounts = entry.get("accounts") or []
            found = None
            for acc in accounts:
                if isinstance(acc, dict) and str(acc.get("id") or "") == rid:
                    acc["tenant_id"] = raw_tid
                    found = acc
                    break
            if found is None:
                raise ConfigError("账户不存在（历史单账户未物化时请先重新保存一次该账户）")
            platform_hub._save_store(ctx, data)
            STORE.audit("tenant_account_assign", "platform", pid,
                        {"account_id": rid, "tenant_id": raw_tid, "by": (cur or {}).get("username", "")})
            _json_response(self, 200, {"assigned": True, "accounts": _platform_accounts_raw()})
            return
        _json_response(self, 404, {"error": "unknown platform endpoint"})

    def _api_post(self, path: str, body: dict) -> None:
        settings = _settings()
        cur = self._current_user()
        # 除 bootstrap / login / logout 外，所有写操作必须已登录并做 RBAC 校验（deny-by-default）
        if path not in ("/api/iam/bootstrap", "/api/iam/login", "/api/iam/logout"):
            if cur is None:
                raise PermissionError("请先登录后再操作")
            _block_platform_ad_ops(cur, path)
            iam.require(cur, _post_permission(path, body))
            _enforce_entitlement(cur, path, body=body)
        if path.startswith("/api/platform/"):
            self._handle_platform_post(path, body, cur)
            return
        if path == "/api/iam/bootstrap":
            key = f"bootstrap|{self._client_ip()}"
            wait = LOGIN_THROTTLE.retry_after(key)
            if wait:
                _json_response(self, 429, {"error": f"尝试过于频繁，请 {wait} 秒后再试"})
                return
            LOGIN_THROTTLE.fail(key)
            if not iam.bootstrap_status(STORE)["initialized"]:
                admin = iam.create_user(
                    STORE,
                    username=str(body.get("username") or "").strip(),
                    password=str(body.get("password") or ""),
                    role="super_admin",
                    display_name=str(body.get("display_name") or "平台管理员"),
                    tenant_id=0, scope="platform",
                )
                token = iam.issue_session(STORE, admin)
                _json_response(self, 200, {"user": admin, "token": token,
                                           "message": "平台超级管理员账号已创建"})
            else:
                _json_response(self, 400, {"error": "已初始化，请直接登录"})
        elif path == "/api/iam/login":
            username = str(body.get("username") or "").strip().lower()[:40]
            key = f"{username}|{self._client_ip()}"
            wait = LOGIN_THROTTLE.retry_after(key)
            if wait:
                _json_response(self, 429, {"error": f"登录尝试过于频繁，请 {wait} 秒后再试"})
                return
            user = iam.authenticate(STORE, str(body.get("username") or ""),
                                    str(body.get("password") or ""))
            if not user:
                LOGIN_THROTTLE.fail(key)
                _json_response(self, 401, {"error": "用户名或密码错误"})
                return
            LOGIN_THROTTLE.reset(key)
            if user.get("scope") == "customer":
                tenant = tenancy.get_tenant(STORE, int(user.get("tenant_id") or 0))
                if not tenant:
                    _json_response(self, 403, {"error": "该账号尚未归属客户，请联系平台管理员"})
                    return
                if not tenancy.tenant_usable(tenant):
                    _json_response(self, 403, {"error": "客户已停用或已到期，请联系平台管理员"})
                    return
            _json_response(self, 200, {"user": user, "token": iam.issue_session(STORE, user)})
        elif path == "/api/iam/logout":
            iam.revoke_session(STORE, str(body.get("token") or self.headers.get("X-Session") or ""))
            _json_response(self, 200, {"ok": True})
        elif path == "/api/notifications":
            raw_tid = _scope_tid(cur)
            tid = 0 if raw_tid is None else raw_tid
            if tid < 0:
                _json_response(self, 200, {"ok": True, "changed": 0, "unread": 0})
                return
            action = str(body.get("action") or "read_all")
            if action == "read":
                ids = body.get("ids")
                if ids is not None and not isinstance(ids, list):
                    raise ConfigError("ids 必须是数组")
                changed = STORE.mark_notifications_read(tid, ids=ids)
            elif action == "read_all":
                changed = STORE.mark_notifications_read(tid)
            else:
                raise ConfigError("未知操作")
            _json_response(self, 200, {"ok": True, "changed": changed,
                                       "unread": STORE.unread_notification_count(tid)})
        elif path == "/api/iam/users":
            user = cur
            iam.require(user, "manage.users")
            actor_platform = _is_platform_user(user)
            actor_tid = _tenant_id_of(user)
            actor_admin = _is_tenant_admin(user)
            action = str(body.get("action") or "create")

            def _target_or_error(uid: int) -> dict:
                target = iam.get_user(STORE, uid)
                if not target:
                    raise ConfigError("用户不存在")
                if not actor_platform and (target.get("scope") != "customer"
                                           or int(target.get("tenant_id") or 0) != actor_tid):
                    raise PermissionError("只能管理本客户的用户")
                return target

            def _guard_customer_target(target: dict, *, self_allowed: bool = False) -> None:
                """Customer admins manage sub-users only; tenant-admin accounts belong to the platform."""
                if actor_platform:
                    return
                if target.get("role") == "admin" and not (self_allowed and int(target["id"]) == int(user["id"])):
                    raise PermissionError("客户管理员账号由平台统一管理，不能在客户侧修改或删除")

            if action == "create":
                if actor_platform:
                    tid = int(body.get("tenant_id") or 0)
                    tenant = tenancy.get_tenant(STORE, tid)
                    if not tenant:
                        raise ConfigError("平台管理员创建用户需要指定有效的 tenant_id（归属客户）")
                    role = str(body.get("role") or "viewer")
                    scope = "customer"
                else:
                    if not actor_admin:
                        raise PermissionError("仅客户管理员可以创建子用户")
                    tid = actor_tid
                    tenant = tenancy.get_tenant(STORE, tid)
                    if not tenant:
                        raise PermissionError("该账号未归属客户，无法创建用户")
                    role = str(body.get("role") or "viewer")
                    if role not in SUB_USER_ROLES:
                        raise ConfigError("客户只能创建子用户（访客 / 分析师 / 投手）；管理员账号请联系平台开通")
                    scope = "customer"
                _user_limit_ok(tenant)
                fscope = _parse_user_scope(body, tenant) if _scope_in_body(body) and role != "admin" else None
                created = iam.create_user(
                    STORE, username=str(body.get("username") or ""),
                    password=str(body.get("password") or ""),
                    role=role,
                    display_name=str(body.get("display_name") or ""),
                    tenant_id=tid, scope=scope, feature_scope=fscope)
                _json_response(self, 200, {"user": created})
            elif action == "update":
                uid = int(body.get("id") or 0)
                target = _target_or_error(uid)
                req_role = body.get("role")
                kwargs: dict[str, Any] = {
                    "active": None if body.get("active") is None else bool(body.get("active")),
                    "display_name": body.get("display_name"),
                    "password": body.get("password") or None,
                }
                if not actor_platform:
                    _guard_customer_target(target, self_allowed=True)
                    self_edit = uid == int(user.get("id") or 0)
                    if target.get("role") == "admin":
                        # Tenant admin editing self: profile/password only.
                        if req_role is not None and req_role != "admin":
                            raise ConfigError("客户管理员角色不能自行变更")
                        if kwargs["active"] is False:
                            raise ConfigError("不能停用当前登录的管理员账号")
                        if _scope_in_body(body):
                            raise ConfigError("客户管理员始终拥有本客户全部权限，不能缩小")
                        kwargs["role"] = None
                    else:
                        if req_role is not None and req_role not in SUB_USER_ROLES:
                            raise ConfigError("子用户角色只能是 访客 / 分析师 / 投手")
                        if self_edit and kwargs["active"] is False:
                            raise ConfigError("不能停用当前登录账号")
                        kwargs["role"] = req_role
                    if _scope_in_body(body):
                        tenant = tenancy.get_tenant(STORE, actor_tid)
                        kwargs["feature_scope"] = _parse_user_scope(body, tenant)
                else:
                    kwargs["role"] = req_role
                    if _scope_in_body(body):
                        tenant = tenancy.get_tenant(STORE, int(target.get("tenant_id") or 0))
                        kwargs["feature_scope"] = _parse_user_scope(body, tenant)
                updated = iam.update_user(STORE, uid, **kwargs)
                _json_response(self, 200, {"user": updated})
            elif action == "reset_password":
                uid = int(body.get("id") or 0)
                target = _target_or_error(uid)
                _guard_customer_target(target)
                updated, pwd = iam.reset_password(STORE, uid, body.get("password") or None)
                _json_response(self, 200, {"user": updated, "password": pwd})
            elif action == "delete":
                uid = int(body.get("id") or 0)
                target = _target_or_error(uid)
                if uid == int(user.get("id") or 0):
                    raise ConfigError("不能删除当前登录账号")
                _guard_customer_target(target)
                iam.delete_user(STORE, uid)
                _json_response(self, 200, {"deleted": True})
            else:
                raise ConfigError(f"未知的 action：{action}")
        elif path == "/api/resources":
            user = self._current_user()
            iam.require(user, "manage.resources")
            res = STORE.add_resource(
                kind=str(body.get("kind") or ""), name=str(body.get("name") or ""),
                config=body.get("config") if isinstance(body.get("config"), dict) else {},
                owner=self._owner(), tenant_id=max(_scope_tid(cur) or 0, 0))
            STORE.audit("resource_add", "resource", res["id"], {"kind": res["kind"], "name": res["name"]})
            _json_response(self, 200, {"resource": res})
        elif (m := re.fullmatch(r"/api/resources/(\d+)", path)):
            user = self._current_user()
            iam.require(user, "manage.resources")
            rid = int(m.group(1))
            existing = STORE.get_resource(rid)
            if not existing:
                raise ConfigError("资源不存在")
            if not _tenant_row_visible(cur, existing):
                raise PermissionError("无权操作该资源")
            action = str(body.get("action") or "delete")
            if action == "update":
                STORE.update_resource(rid, name=body.get("name"), config=body.get("config"))
                _json_response(self, 200, {"resource": STORE.get_resource(rid)})
            elif action == "delete":
                STORE.delete_resource(rid)
                _json_response(self, 200, {"deleted": True})
            else:
                raise ConfigError(f"未知的 action：{action}")
        elif path == "/api/strategies":
            user = self._current_user()
            iam.require(user, "manage.resources")
            tpl = STORE.save_strategy(
                str(body.get("name") or "").strip(),
                body.get("config") if isinstance(body.get("config"), dict) else {},
                owner=self._owner(), tenant_id=max(_scope_tid(cur) or 0, 0))
            STORE.audit("strategy_save", "strategy", tpl["id"], {"name": tpl["name"]})
            _json_response(self, 200, {"strategy": tpl})
        elif (m := re.fullmatch(r"/api/strategies/(\d+)/delete", path)):
            iam.require(cur, "manage.resources")
            sid = int(m.group(1))
            target = next((x for x in STORE.list_strategies() if int(x["id"]) == sid), None)
            if not target:
                raise ConfigError("策略组不存在")
            if not _tenant_row_visible(cur, target):
                raise PermissionError("无权操作该策略组")
            STORE.delete_strategy(sid)
            _json_response(self, 200, {"deleted": True})
        elif path == "/api/quotas":
            iam.require(self._current_user(), "manage.users")
            scope = str(body.get("scope") or "default").strip()
            q = STORE.save_quota(scope, body.get("config") if isinstance(body.get("config"), dict) else {})
            STORE.audit("quota_save", "quota", scope, q["config"])
            _json_response(self, 200, {"quota": q})
        elif (m := re.fullmatch(r"/api/quotas/([^/]+)/delete", path)):
            iam.require(self._current_user(), "manage.users")
            STORE.delete_quota(unquote(m.group(1)))
            _json_response(self, 200, {"deleted": True})
        elif path == "/api/resources/cross-preview":
            iam.require(cur, "run.dry")
            spec = dict(body)
            if cur and not _is_platform_user(cur):
                for field in ("geos", "audiences", "copy_packs"):
                    for rid in spec.get(field) or []:
                        res = STORE.get_resource(int(rid)) if str(rid).isdigit() else None
                        if not res or not _tenant_row_visible(cur, res):
                            raise PermissionError("资源不存在或不属于当前客户")
            preview = resource_hub.cross_preview(STORE, spec)
            _json_response(self, 200, preview)
        elif path == "/api/quota/evaluate":
            actor = self._owner() or str(body.get("actor") or "")
            decision = safety.check_quota(
                STORE, requested=int(body.get("requested") or 0), actor=actor)
            _json_response(self, 200, decision)
        elif path == "/api/config":
            allowed = {"access_token", "app_secret", "app_id", "api_backend", "account_id", "page_id",
                       "api_version", "task_concurrency", "sub_task_concurrency", "timeout",
                       "max_attempts", "retry_base_delay", "ledger_dir"}
            current = {}
            if _config_path().is_file():
                current = json.loads(_config_path().read_text(encoding="utf-8"))
            token = str(body.get("access_token") or "").strip()
            secret = str(body.get("app_secret") or "").strip()
            existing = _read_vault()
            changed = False
            if token:
                existing["access_token"] = token
                current["access_token"] = ""
                changed = True
            if secret:
                existing["app_secret"] = secret
                changed = True
            if changed:
                _write_vault(existing)
                current.pop("app_secret", None)
                STORE.audit("config_secret_update", "vault", "secrets",
                            {"fields": sorted(existing.keys()),
                             "scheme": vault.scheme(VAULT_PATH.read_text(encoding="utf-8").strip())})
            for key, value in body.items():
                if key in allowed and key not in ("access_token", "app_secret"):
                    current[key] = value
            _config_path().write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
            _json_response(self, 200, {"saved": True, "settings": _settings().redacted()})
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)/adapter/plan", path)):
            pid = m.group(1)
            values = body.get("values")
            if not isinstance(values, dict):
                raise ConfigError("需要 values 对象")
            target = body.get("target") if isinstance(body.get("target"), dict) else {}
            account = str(target.get("account_id") or body.get("account_id") or "").strip()
            if not account:
                dup = body.get("account") if isinstance(body.get("account"), dict) else {}
                account = str(dup.get("account_id") or dup.get("primary") or "").strip()
            _json_response(self, 200, {"plan": adapters.build_steps(pid, values, account, target)})
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)/test", path)):
            result = platform_hub.test_platform(_platform_ctx(), m.group(1), live=bool(body.get("live")))
            _json_response(self, 200, result)
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)/accounts", path)):
            payload = dict(body)
            if cur and not _is_platform_user(cur):
                mtid = int(cur.get("tenant_id") or 0)
                payload["tenant_id"] = mtid
                tenant = _tenant_of(cur)
                limit = int((tenancy.normalize_features((tenant or {}).get("features")).get("limits") or {}).get("max_accounts") or 0)
                if limit > 0:
                    owned = sum(1 for r in _platform_accounts_raw() if int(r["tenant_id"]) == mtid)
                    if owned >= limit:
                        raise PermissionError(f"该客户已达投放账户数上限（{limit}），请联系平台管理员调整")
            elif payload.get("tenant_id") is not None and int(payload.get("tenant_id") or 0) > 0:
                if not tenancy.get_tenant(STORE, int(payload.get("tenant_id"))):
                    raise ConfigError("归属客户不存在")
            res = platform_hub.add_account(_platform_ctx(), m.group(1), payload)
            res["summary"] = _scope_platforms_payload(platform_hub.list_platforms(_platform_ctx()), cur)["summary"]
            if res.get("account") is not None:
                res["account"] = dict(res["account"], tenant_id=int(payload.get("tenant_id") or 0))
            _json_response(self, 200, {"saved": True, **res})
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)/accounts/check", path)):
            aid = str(body.get("aid") or "").strip() or None
            res = platform_hub.check_account(_platform_ctx(), m.group(1), body, aid=aid)
            _json_response(self, 200, res)
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)/accounts/([a-z0-9_]+)", path)):
            if not _account_record_visible(cur, m.group(1), m.group(2)):
                raise PermissionError("该投放账户不属于当前客户")
            res = platform_hub.update_account(_platform_ctx(), m.group(1), m.group(2), body)
            res["summary"] = _scope_platforms_payload(platform_hub.list_platforms(_platform_ctx()), cur)["summary"]
            _json_response(self, 200, {"saved": True, **res})
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)/accounts/([a-z0-9_]+)/delete", path)):
            if not _account_record_visible(cur, m.group(1), m.group(2)):
                raise PermissionError("该投放账户不属于当前客户")
            res = platform_hub.delete_account(_platform_ctx(), m.group(1), m.group(2))
            res["summary"] = _scope_platforms_payload(platform_hub.list_platforms(_platform_ctx()), cur)["summary"]
            _json_response(self, 200, {"saved": True, **res})
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)/accounts/([a-z0-9_]+)/default", path)):
            if not _account_record_visible(cur, m.group(1), m.group(2)):
                raise PermissionError("该投放账户不属于当前客户")
            res = platform_hub.default_account(_platform_ctx(), m.group(1), m.group(2))
            res["summary"] = _scope_platforms_payload(platform_hub.list_platforms(_platform_ctx()), cur)["summary"]
            _json_response(self, 200, {"saved": True, **res})
        elif (m := re.fullmatch(r"/api/platforms/([a-z0-9_]+)", path)):
            state = platform_hub.save_platform(_platform_ctx(), m.group(1), body)
            _json_response(self, 200, {"saved": True, "platform": state,
                                       "summary": platform_hub.list_platforms(_platform_ctx())["summary"]})
        elif path == "/api/tasks":
            document = body.get("document")
            if not isinstance(document, dict):
                raise ConfigError("'document' must be an object")
            _validate_document_scope(cur, document)
            target_tasks = _tasks_path_for(cur)
            if not _is_platform_user(cur):
                if _scope_tid(cur) is None or (_scope_tid(cur) or 0) <= 0:
                    raise PermissionError("仅客户用户可保存自己的任务文档")
                target_tasks = ROOT / f"tasks.tenant{int(_scope_tid(cur) or 0)}.json"
                # Sub-user narrowed to some channels: never let them overwrite
                # tasks belonging to channels outside their scope.
                scope = iam.feature_scope_of(cur)
                if scope is not None and "channels" in scope and target_tasks.is_file():
                    try:
                        existing = json.loads(target_tasks.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        existing = {}
                    channels, _ = _allowed_sets(cur) or (set(), set())
                    old_tasks = existing.get("tasks") if isinstance(existing, dict) else None
                    hidden = [t for t in (old_tasks if isinstance(old_tasks, list) else [])
                              if isinstance(t, dict) and str(t.get("platform") or "facebook") not in channels]
                    merged = dict(document)
                    merged["tasks"] = hidden + list(document.get("tasks") or [])
                    document = merged
            target_tasks.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
            _json_response(self, 200, {"saved": True, "path": "客户任务文件" if not _is_platform_user(cur) else str(target_tasks)})
        elif path == "/api/jobs/start":
            document = body.get("document")
            plat_in = str(body.get("platform") or "").strip()
            fallback_acct = settings.account_id if _is_platform_user(cur) else ""
            fallback_page = settings.page_id if _is_platform_user(cur) else ""
            if document is None and plat_in and plat_in != "facebook" and isinstance(body.get("values"), dict):
                if bool(body.get("live")):
                    raise ConfigError(
                        f"{platform_hub.platform_label(plat_in)} 真实投放执行器尚未联调：当前支持干跑生成 API 载荷，"
                        "请先关闭「真实执行」再提交")
                targets_in = body.get("targets") if isinstance(body.get("targets"), list) else []
                tasks_in = adapters.build_tasks(plat_in, body["values"], targets_in)
                document = {"tasks": tasks_in}
            if document is None and isinstance(body.get("form"), dict):
                form = body["form"]
                target_list = body.get("targets") if isinstance(body.get("targets"), list) else []
                if target_list:
                    tasks = []
                    seen_names: set[str] = set()
                    for t in target_list:
                        if not isinstance(t, dict):
                            continue
                        plat = str(t.get("platform") or "facebook")
                        if plat != "facebook":
                            raise ConfigError(
                                f"{platform_hub.platform_label(plat)} 渠道适配器尚未接入，暂不支持投放"
                            )
                        merged = dict(form)
                        merged["account_id"] = str(t.get("account_id") or merged.get("account_id") or "")
                        merged["page_id"] = str(t.get("page_id") or merged.get("page_id") or "")
                        base_name = str(form.get("name") or "未命名任务")
                        label = str(t.get("name") or "").strip()
                        if label:
                            merged["name"] = f"{base_name} · {label}"
                        if merged["name"] in seen_names:
                            merged["name"] = f"{merged['name']} ({t.get('account_id') or len(tasks) + 1})"
                        seen_names.add(merged["name"])
                        tasks.append(form_to_task(merged, fallback_account="", fallback_page=""))
                    if not tasks:
                        raise ConfigError("已选投放账户为空")
                    document = {"tasks": tasks}
                else:
                    if not _is_platform_user(cur):
                        form = dict(form)
                        form["account_id"] = str(form.get("account_id") or "").strip()
                    task = form_to_task(form, fallback_account=fallback_acct,
                                        fallback_page=fallback_page)
                    document = {"tasks": [task]}
            if not isinstance(document, dict):
                raise ConfigError("需要提供 document 或 form")
            _validate_document_scope(cur, document)
            live = bool(body.get("live"))
            if live:
                require_live_credentials(settings)
            job_tenant = max(_scope_tid(cur) or 0, 0) if not _is_platform_user(cur) else 0
            job = JOBS.start(settings, document, live=live, tenant_id=job_tenant)
            _json_response(self, 200, {"job": {k: job.get(k) for k in (
                "id", "name", "mode", "status", "progress", "total", "success", "failed", "created_at")}})
        elif path == "/api/jobs/clear":
            cleared = JOBS.clear(tenant_id=_scope_tid(cur))
            _json_response(self, 200, {"cleared": cleared, "jobs": _scoped_jobs(cur, brief=True)})
        elif (m := re.fullmatch(r"/api/jobs/(\d+)/(cancel|retry)", path)):
            job_id, action = int(m.group(1)), m.group(2)
            probe = JOBS.get(job_id)
            if not probe:
                raise ConfigError("任务不存在")
            if not _job_visible(cur, probe):
                raise PermissionError("无权操作该任务")
            if action == "cancel":
                job = JOBS.cancel(job_id)
                STORE.audit("job_cancel", "job", job_id)
                _json_response(self, 200, {"job": {k: job.get(k) for k in (
                    "id", "name", "status", "progress", "success", "failed", "skipped", "total")}})
            else:
                job = JOBS.retry(job_id, settings)
                STORE.audit("job_retry", "job", job_id, {"new_job": job["id"]})
                _json_response(self, 200, {"job": {k: job.get(k) for k in (
                    "id", "name", "mode", "status", "total", "created_at")}})
        elif path == "/api/form-to-task":
            form = body.get("form")
            if not isinstance(form, dict):
                raise ConfigError("'form' must be an object")
            fb_acc = settings.account_id if _is_platform_user(cur) else ""
            fb_page = settings.page_id if _is_platform_user(cur) else ""
            task = form_to_task(form, fallback_account=fb_acc, fallback_page=fb_page)
            if not _is_platform_user(cur):
                acc = str(task.get("account_id") or "")
                if not _account_visible(cur, acc):
                    raise PermissionError(f"投放账户 {acc} 不属于当前客户或未开通，请先在「渠道接入」添加自有账户")
            _json_response(self, 200, {"task": task})
        elif path == "/api/preview":
            document = body.get("document")
            if not isinstance(document, dict):
                raise ConfigError("'document' must be an object")
            _validate_document_scope(cur, document)
            plans = build_plan(settings, document)
            _json_response(self, 200, {
                "tasks": [
                    {"task": p.name, "account_id": p.account_id or "(from config)",
                     "platform": getattr(p, "platform", "facebook"),
                     "campaign": p.campaign,
                     **({"steps": getattr(p, "steps", [])} if getattr(p, "platform", None) else {}),
                     "units": [{"asset": u.asset, "creative": u.creative,
                                "adset": u.adset, "ad": u.ad} for u in p.units]}
                    for p in plans
                ],
                "summary": {"tasks": len(plans), "units": sum(len(p.units) for p in plans)},
                "warnings": preflight(plans),
                "mode": "preview (no requests sent)",
            })
        elif path == "/api/run":
            document = body.get("document")
            live = bool(body.get("live"))
            if not isinstance(document, dict):
                raise ConfigError("'document' must be an object")
            _validate_document_scope(cur, document)
            if live:
                require_live_credentials(settings)
            plans = build_plan(settings, document)
            client = make_client(settings, live=live)
            ledger = Ledger(str(ROOT / settings.ledger_dir))
            runner = TaskRunner(settings, client, ledger, store=STORE)
            results = runner.run(plans)
            _json_response(self, 200, {
                "mode": "live" if live else "dry-run",
                "ledger": ledger.path.name if ledger.path else None,
                "results": results,
                "failed_steps": [r for r in runner.records if r.get("status") == "failed"],
                "request_count": len(client.calls),
            })
        elif path == "/api/templates":
            name = str(body.get("name") or "").strip()
            config = body.get("config")
            if not name or not isinstance(config, dict):
                raise ConfigError("需要 name 与 config 对象")
            tpl = STORE.save_template(name, config, tenant_id=max(_scope_tid(cur) or 0, 0))
            STORE.audit("template_save", "template", tpl.get("id"), {"name": name})
            _json_response(self, 200, {"template": tpl})
        elif (m := re.fullmatch(r"/api/templates/(\d+)/delete", path)):
            tid_tpl = int(m.group(1))
            tpl_target = STORE.get_template(tid_tpl)
            if not tpl_target:
                raise ConfigError("模板不存在")
            if not _tenant_row_visible(cur, tpl_target):
                raise PermissionError("无权操作该模板")
            STORE.delete_template(tid_tpl)
            STORE.audit("template_delete", "template", m.group(1))
            _json_response(self, 200, {"deleted": True})
        elif (m := re.fullmatch(r"/api/assets/(\d+)/(update|delete)", path)):
            asset_id = int(m.group(1))
            asset = STORE.get_asset(asset_id)
            if not asset:
                raise ConfigError("素材不存在")
            if not _tenant_row_visible(cur, asset):
                raise PermissionError("无权操作该素材")
            if m.group(2) == "update":
                STORE.update_asset(asset_id, language=body.get("language"), tags=body.get("tags"))
                STORE.audit("asset_update", "asset", asset_id, body)
                _json_response(self, 200, {"asset": STORE.get_asset(asset_id)})
            else:
                try:
                    Path(asset["path"]).unlink(missing_ok=True)
                except OSError:
                    pass
                STORE.delete_asset(asset_id)
                STORE.audit("asset_delete", "asset", asset_id, {"filename": asset["filename"]})
                _json_response(self, 200, {"deleted": True})
        elif path == "/api/dramas":
            action = str(body.get("action") or "create")
            raw_dtid = _scope_tid(cur)
            dtid = 0 if raw_dtid is None else max(raw_dtid, 0)

            def _drama_fields(src: dict) -> dict:
                out: dict[str, Any] = {}
                for key in ("name", "short_name", "package_name", "landing_page", "note"):
                    if key in src:
                        out[key] = str(src.get(key) or "").strip()[:200]
                for key in ("target_cpa", "target_roas"):
                    if key in src and str(src.get(key) if src.get(key) is not None else "").strip() != "":
                        try:
                            out[key] = max(0.0, float(src.get(key)))
                        except (TypeError, ValueError) as exc:
                            raise ConfigError(f"{key} 必须是数字") from exc
                if "status" in src and src.get("status") is not None:
                    st = str(src.get("status") or "").strip()
                    if st not in _DRAMA_STATUSES:
                        raise ConfigError("状态只能是 投放中 / 已暂停 / 已归档")
                    out["status"] = st
                return out

            if action == "create":
                fields = _drama_fields(body)
                if not fields.get("name"):
                    raise ConfigError("剧目名称必填")
                if any(str(d.get("name") or "") == fields["name"] for d in STORE.list_dramas(tenant_id=dtid)):
                    raise ConfigError("同名剧目已存在")
                fields.setdefault("status", "active")
                drama = STORE.add_drama(tenant_id=dtid, **fields)
                STORE.audit("drama_create", "drama", drama.get("id"), {"name": drama.get("name")},
                            tenant_id=dtid)
                _json_response(self, 200, {"drama": drama})
            elif action == "update":
                did = int(body.get("id") or 0)
                target = STORE.get_drama(did)
                if not target or not _tenant_row_visible(cur, target):
                    raise PermissionError("无权操作该剧目")
                fields = _drama_fields(body)
                if "name" in fields and not fields["name"]:
                    raise ConfigError("剧目名称必填")
                if fields.get("name") and fields["name"] != target.get("name"):
                    clash = [d for d in STORE.list_dramas(tenant_id=int(target.get("tenant_id") or 0))
                             if str(d.get("name") or "") == fields["name"] and d.get("id") != did]
                    if clash:
                        raise ConfigError("同名剧目已存在")
                drama = STORE.update_drama(did, **fields)
                STORE.audit("drama_update", "drama", did, {"name": drama.get("name")},
                            tenant_id=int(target.get("tenant_id") or 0))
                _json_response(self, 200, {"drama": drama})
            elif action == "delete":
                did = int(body.get("id") or 0)
                target = STORE.get_drama(did)
                if not target or not _tenant_row_visible(cur, target):
                    raise PermissionError("无权操作该剧目")
                STORE.delete_drama(did)
                STORE.audit("drama_delete", "drama", did, {"name": target.get("name")},
                            tenant_id=int(target.get("tenant_id") or 0))
                _json_response(self, 200, {"deleted": True})
            else:
                raise ConfigError("未知操作")
        elif path == "/api/reports/schedules":
            action = str(body.get("action") or "save")
            raw_stid = _scope_tid(cur)
            stid = 0 if raw_stid is None else max(raw_stid, 0)
            if action == "save":
                sid = int(body.get("id") or 0)
                name = str(body.get("name") or "").strip()[:80]
                group_by = str(body.get("group_by") or "date")
                if group_by not in STORE.REPORT_SCHEDULE_GROUP_BY:
                    raise ConfigError("分组维度只能是 date / campaign / account / project / optimizer / department")
                try:
                    days = int(body.get("days") or 7)
                except (TypeError, ValueError) as exc:
                    raise ConfigError("天数必须是整数") from exc
                days = max(1, min(90, days))
                platform = str(body.get("platform") or "").strip()
                if platform and platform not in tenancy.CHANNEL_LABELS:
                    raise ConfigError("渠道不合法")
                if platform and not _is_platform_user(cur):
                    allowed_ch, _ = _allowed_sets(cur) or (set(), set())
                    if platform not in allowed_ch:
                        raise PermissionError(_entitlement_msg(cur, "channel", platform))
                try:
                    cadence = int(body.get("cadence_minutes") or 1440)
                except (TypeError, ValueError) as exc:
                    raise ConfigError("频率不合法") from exc
                if cadence not in STORE.REPORT_SCHEDULE_CADENCES:
                    raise ConfigError("频率只能是 30 分钟 / 1 小时 / 3 小时 / 6 小时 / 12 小时 / 每天")
                enabled = bool(body.get("enabled", True))
                if sid:
                    target = STORE.get_report_schedule(sid)
                    if not target or not _tenant_row_visible(cur, target):
                        raise PermissionError("无权操作该定时报表")
                    if not name:
                        name = str(target.get("name") or "") or "定时报表"
                    sch = STORE.update_report_schedule(
                        sid, name=name, group_by=group_by, days=days, platform=platform,
                        cadence_minutes=cadence, enabled=enabled)
                    STORE.audit("report_schedule_update", "report_schedule", sid, {"name": name},
                                tenant_id=int(target.get("tenant_id") or 0))
                else:
                    if not name:
                        raise ConfigError("报表名称必填")
                    if len(STORE.list_report_schedules(tenant_id=stid)) >= 15:
                        raise ConfigError("定时报表数量已达上限（15）")
                    sch = STORE.add_report_schedule(
                        name=name, group_by=group_by, days=days, platform=platform,
                        cadence_minutes=cadence, enabled=enabled, tenant_id=stid)
                    STORE.audit("report_schedule_create", "report_schedule", sch.get("id"),
                                {"name": name}, tenant_id=stid)
                _json_response(self, 200, {"schedule": sch})
            elif action == "toggle":
                sid = int(body.get("id") or 0)
                target = STORE.get_report_schedule(sid)
                if not target or not _tenant_row_visible(cur, target):
                    raise PermissionError("无权操作该定时报表")
                enabled = bool(body.get("enabled"))
                sch = STORE.update_report_schedule(sid, enabled=enabled)
                STORE.audit("report_schedule_toggle", "report_schedule", sid, {"enabled": enabled},
                            tenant_id=int(target.get("tenant_id") or 0))
                _json_response(self, 200, {"schedule": sch})
            elif action == "delete":
                sid = int(body.get("id") or 0)
                target = STORE.get_report_schedule(sid)
                if not target or not _tenant_row_visible(cur, target):
                    raise PermissionError("无权操作该定时报表")
                STORE.delete_report_schedule(sid)
                STORE.audit("report_schedule_delete", "report_schedule", sid,
                            {"name": target.get("name")}, tenant_id=int(target.get("tenant_id") or 0))
                _json_response(self, 200, {"deleted": True})
            elif action == "run":
                sid = int(body.get("id") or 0)
                target = STORE.get_report_schedule(sid)
                if not target or not _tenant_row_visible(cur, target):
                    raise PermissionError("无权操作该定时报表")
                result = _run_report_schedule(target)
                _json_response(self, 200, {"ran": True, **result})
            else:
                raise ConfigError("未知操作")
        elif path == "/api/reports/demo":
            days = max(1, min(60, int(body.get("days") or 7)))
            accounts = body.get("accounts") if isinstance(body.get("accounts"), list) else None
            demo_platform = str(body.get("platform") or "facebook")
            if cur and not _is_platform_user(cur):
                allowed = _scoped_account_ids(cur) or set()
                if accounts:
                    bad = [a for a in accounts if str(a) not in allowed]
                    if bad:
                        raise PermissionError("包含不属于当前客户的账户：请先在「渠道接入」添加自有账户")
                else:
                    accounts = sorted(allowed)
                    if not accounts:
                        raise ConfigError("当前客户尚无自有投放账户；请先在「渠道接入」添加账户，或由平台管理员归属账户")
            written = reports.generate_demo_insights(STORE, accounts, days=days, platform=demo_platform)
            STORE.audit("reports_demo", "insights", "", {"days": days, "rows": written})
            _json_response(self, 200, {"written": written, "days": days})
        elif path == "/api/reports/sync":
            if not body.get("live"):
                raise ConfigError("同步需要勾选真实连接（live=true）")
            default_acct = settings.account_id if _is_platform_user(cur) else ""
            account_id = str(body.get("account_id") or default_acct or "").strip()
            if cur and not _is_platform_user(cur) and not _account_visible(cur, account_id):
                raise PermissionError("只能同步当前客户名下的投放账户")
            since, until = str(body.get("since") or ""), str(body.get("until") or "")
            if not account_id or not since or not until:
                raise ConfigError("需要 account_id / since / until")
            rows = reports.sync_account_insights(
                STORE, settings, account_id, since, until, str(body.get("level") or "campaign"))
            STORE.audit("reports_sync", "insights", account_id, {"rows": rows, "since": since, "until": until})
            _json_response(self, 200, {"synced": rows})
        elif path == "/api/safety/config":
            raw_key = str(body.get("key") or "default")
            key = _tenant_key(cur, raw_key)
            cfg = safety.validate_config(body.get("config") or {})
            if cur and not _is_platform_user(cur) and cfg.get("account_id"):
                if not _account_visible(cur, str(cfg["account_id"])):
                    raise PermissionError("只能为该客户名下的投放账户配置护栏")
            saved = STORE.save_safety_config(key, cfg)
            STORE.audit("safety_config_save", "safety", key, {"config": cfg})
            _json_response(self, 200, {"key": raw_key, "config": cfg,
                                       "updated_at": saved.get("updated_at")})
        elif path == "/api/safety/config/delete":
            raw_key = str(body.get("key") or "default")
            key = _tenant_key(cur, raw_key)
            STORE.delete_safety_config(key)
            STORE.audit("safety_config_delete", "safety", key, {})
            _json_response(self, 200, {"deleted": True})
        elif path == "/api/safety/evaluate":
            raw_key = str(body.get("key") or "default")
            key = _tenant_key(cur, raw_key)
            saved = STORE.get_safety_config(key) or {}
            cfg = dict(saved.get("config") or {})
            cfg.update({k: v for k, v in (body.get("config") or {}).items()
                        if k in safety.DEFAULT_CONFIG})
            if cur and not _is_platform_user(cur) and cfg.get("account_id"):
                if not _account_visible(cur, str(cfg["account_id"])):
                    raise PermissionError("只能评估当前客户名下的投放账户")
            result = safety.evaluate(STORE, cfg, account_ids=_scoped_account_ids(cur))
            STORE.audit("safety_evaluate", "safety", key,
                        {"status": result["status"], "spend": result["spend"],
                         "breaches": len(result["breaches"]),
                         "proposals": len(result["proposals"])})
            _json_response(self, 200, result)
        elif path == "/api/creative/check":
            source = str(body.get("source") or "manual")
            items = (creative.items_from_assets(STORE, tenant_id=_scope_tid(cur)) if source == "assets"
                     else body.get("items") or [])
            if not isinstance(items, list):
                raise ConfigError("items 必须是数组")
            threshold = float(body.get("threshold") or 0.55)
            if not (0 < threshold <= 1):
                raise ConfigError("threshold 必须在 0-1 之间")
            _json_response(self, 200, creative.check(items, threshold=threshold))
        elif path == "/api/learning/review":
            task = body.get("task") or {}
            baseline = body.get("baseline")
            if not isinstance(task, dict) or (baseline is not None and not isinstance(baseline, dict)):
                raise ConfigError("task / baseline 必须是对象")
            _json_response(self, 200, learning.review(task, baseline=baseline))
        elif path == "/api/ads-archive/search":
            if not bool(body.get("live")):
                _json_response(self, 200, {
                    "available": False, "dry_run": True, "data": None,
                    "reason": "Ad Library 是只读外部查询；请显式勾选 live 后再搜索",
                })
                return
            require_live_credentials(settings)
            q = str(body.get("q") or "").strip()
            if not q:
                raise ConfigError("请填写搜索关键词")
            params = {
                "q": q, "search_type": str(body.get("search_type") or "ALL"),
                "limit": min(50, max(1, int(body.get("limit") or 10))),
                "fields": "id,page_name,ad_creative_link_titles,ad_creative_link_descriptions,"
                          "ad_creative_bodies,ad_delivery_start_time,ad_delivery_stop_time,currency",
            }
            if body.get("country"):
                params["ad_reached_countries"] = str(body["country"]).upper()
            client = make_client(settings, live=True)
            data = client.search_ads_archive(params)
            STORE.audit("ads_archive_search", "ads_archive", q[:80], {"params": params})
            _json_response(self, 200, {"available": True, "dry_run": False, "data": data})
        elif path == "/api/signals/capi/audit":
            raw_key = str(body.get("key") or "capi")
            key = _tenant_key(cur, raw_key)
            cfg = signals.normalize_config(body.get("config") or {})
            STORE.save_signal_config(key, cfg)
            result = signals.audit_config(cfg)
            STORE.audit("signal_capi_audit", "signal", key,
                        {"events": len(cfg["events"]), "summary": result["summary"]})
            _json_response(self, 200, result)
        elif path == "/api/signals/capi/live":
            dataset_id = str(body.get("dataset_id") or "").strip()
            agent_name = str(body.get("agent_name") or "").strip()
            live = bool(body.get("live"))
            result = signals.audit_online(settings, dataset_id, agent_name, live=live)
            STORE.audit("signal_capi_live", "signal", dataset_id,
                        {"live": live, "available": bool(result.get("available")),
                         "reason": result.get("reason", "")})
            _json_response(self, 200, result)
        elif path == "/api/signals/config/delete":
            raw_key = str(body.get("key") or "capi")
            key = _tenant_key(cur, raw_key)
            STORE.delete_signal_config(key)
            STORE.audit("signal_config_delete", "signal", key, {})
            _json_response(self, 200, {"deleted": True})
        elif path == "/api/targets":
            account_id = str(body.get("account_id") or "").strip()
            if cur and not _is_platform_user(cur):
                if not account_id or not _account_visible(cur, account_id):
                    raise PermissionError("投放目标必须绑定当前客户名下的投放账户")
            config = target_hub.validate_target(body.get("config") or {})
            row = STORE.save_goal(account_id, config)
            STORE.audit("target_save", "goal", account_id, {"config": config})
            _json_response(self, 200, {"saved": True, "goal": row,
                                       "derived": target_hub.derive(config)})
        elif path == "/api/targets/delete":
            account_id = str(body.get("account_id") or "").strip()
            if cur and not _is_platform_user(cur):
                if not account_id or not _account_visible(cur, account_id):
                    raise PermissionError("投放目标必须绑定当前客户名下的投放账户")
            STORE.delete_goal(account_id)
            STORE.audit("target_delete", "goal", account_id, {})
            _json_response(self, 200, {"deleted": True})
        elif path == "/api/growth/plan":
            kind = str(body.get("type") or "test")
            if kind == "test":
                plan = growth.plan_test(body)
            elif kind == "scale":
                plan = growth.plan_scale(body)
            else:
                raise ConfigError("规划类型只能是 test / scale")
            STORE.audit("growth_plan", "growth", "", {"type": kind, "account_id": plan.get("account_id")})
            _json_response(self, 200, {"plan": plan})
        elif path == "/api/rules":
            name = str(body.get("name") or "").strip()
            if not name:
                raise ConfigError("规则名称必填")
            config = rules.validate_config(body.get("config") or {})
            rule = STORE.add_rule(name, config, enabled=bool(body.get("enabled", True)),
                                  tenant_id=max(_scope_tid(cur) or 0, 0))
            STORE.audit("rule_create", "rule", rule.get("id"), {"name": name, "config": config})
            _json_response(self, 200, {"rule": rule})
        elif (m := re.fullmatch(r"/api/rules/(\d+)/(toggle|delete)", path)):
            rule_id = int(m.group(1))
            rule_target = STORE.get_rule(rule_id)
            if not rule_target:
                raise ConfigError("规则不存在")
            if not _tenant_row_visible(cur, rule_target):
                raise PermissionError("无权操作该规则")
            if m.group(2) == "toggle":
                enabled = bool(body.get("enabled"))
                STORE.set_rule_enabled(rule_id, enabled)
                STORE.audit("rule_toggle", "rule", rule_id, {"enabled": enabled})
                _json_response(self, 200, {"rule": STORE.get_rule(rule_id)})
            else:
                STORE.delete_rule(rule_id)
                STORE.audit("rule_delete", "rule", rule_id)
                _json_response(self, 200, {"deleted": True})
        elif path == "/api/rules/run":
            live = bool(body.get("live"))
            rule_id = body.get("rule_id")
            if rule_id is not None:
                rule = STORE.get_rule(int(rule_id))
                if not rule:
                    raise ConfigError("规则不存在")
                if not _tenant_row_visible(cur, rule):
                    raise PermissionError("无权执行该规则")
                result = [rules.evaluate_rule(STORE, rule, settings, live=live)]
            elif cur and not _is_platform_user(cur):
                result = [rules.evaluate_rule(STORE, r, settings, live=live)
                          for r in STORE.list_rules(tenant_id=_scope_tid(cur)) if r.get("enabled")]
            else:
                result = rules.evaluate_all(STORE, settings, live=live)
            # 通知中心：规则巡检结果（命中的才记一条，避免噪声）
            try:
                raw_tid = _scope_tid(cur)
                note_tid = 0 if raw_tid is None else max(raw_tid, 0)
                for item in result:
                    summary = item.get("summary") or {}
                    matched = int(summary.get("matched") or 0)
                    if matched <= 0:
                        continue
                    acted = int(summary.get("acted") or 0)
                    STORE.add_notification(
                        tenant_id=note_tid, kind="rule",
                        title=f"规则命中：{item.get('rule_name') or ('#' + str(item.get('rule_id') or ''))}",
                        body=(f"命中 {matched} 个对象 · 生成 {acted} 条"
                              f"{'提议（dry-run）' if item.get('dry_run') else '执行'}"
                              f" · 评估 {summary.get('evaluated', 0)} 个"),
                        link="#rules",
                    )
            except Exception:  # noqa: BLE001 – notification is best-effort
                pass
            _json_response(self, 200, {"results": result, "live": live})
        elif path == "/api/rules/rollback":
            run_id = int(body.get("run_id") or 0)
            if not run_id:
                raise ConfigError("需要 run_id")
            probe_run = STORE.get_rule_run(run_id)
            if not probe_run:
                raise ConfigError("执行记录不存在")
            probe_rule = STORE.get_rule(int(probe_run.get("rule_id") or 0))
            if cur and not _is_platform_user(cur) and (not probe_rule or not _tenant_row_visible(cur, probe_rule)):
                raise PermissionError("无权回滚该规则的执行记录")
            outcome = rules.rollback_run(STORE, settings, run_id, live=bool(body.get("live")))
            _json_response(self, 200, {"rollback": outcome})
        else:
            _json_response(self, 404, {"error": "unknown endpoint"})


def serve(host: str = "127.0.0.1", port: int = 8765) -> None:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ConfigError("console only binds to loopback addresses")
    if not WEB.is_dir():
        raise ConfigError(f"web assets missing: {WEB}")
    server = ThreadingHTTPServer((host, port), ConsoleHandler)
    threading.Thread(target=_schedule_loop, name="report-scheduler", daemon=True).start()
    print(f"local console: http://{host}:{port}/ (dry-run by default, Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
