"""Thin client for the public Facebook Graph API (stdlib only).

All writes are dry-run by default. Construct with live=True only when the
operator explicitly asks to send requests. No third-party service is involved.

Covers the endpoints the toolkit uses today plus forward-looking ones kept
behind stable method names: paging, entity list/delete/copy, ad previews,
Ad Library search, async insights reports, batch calls, token debug, pages,
permissions and video processing status. App Secret Proof is added
automatically when `settings.app_secret` is configured.
"""
from __future__ import annotations

import json
import mimetypes
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .auth import appsecret_proof
from .config import Settings
from .errors import AUTH, NETWORK, ClassifiedError, classify


class GraphAPIError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        subcode: int | None = None,
        details: Any = None,
        info: ClassifiedError | None = None,
    ):
        self.raw_message = message
        self.code = code
        self.subcode = subcode
        self.details = details
        self.info = info or classify(code, message, subcode)
        self.error_class = self.info.error_class
        self.retryable = self.info.retryable
        super().__init__(self.info.format(message))


@dataclass
class Call:
    method: str
    path: str
    params: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {"method": self.method, "path": self.path, "params": self.params}


class GraphClient:
    def __init__(self, settings: Settings, *, live: bool = False):
        self.settings = settings
        self.live = live
        self.calls: list[Call] = []
        self.last_usage: dict[str, Any] = {}

    # ---- auth ------------------------------------------------------
    def _auth_params(self) -> dict[str, str]:
        params = {"access_token": self.settings.access_token}
        secret = getattr(self.settings, "app_secret", "") or ""
        token = self.settings.access_token or ""
        if secret and token:
            params["appsecret_proof"] = appsecret_proof(token, secret)
        return params

    # ---- transport -------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        multipart: tuple[str, str] | None = None,
    ) -> Any:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        call = Call(method, path, params)
        self.calls.append(call)

        if not self.live:
            return {"dry_run": True, "id": f"dry_{path.strip('/').replace('/', '_')}_{len(self.calls)}"}

        url = f"{self.settings.base_url}/{path.lstrip('/')}"
        body: bytes | None = None
        headers: dict[str, str] = {"Accept": "application/json"}

        if method in ("GET", "DELETE"):
            query = dict(params)
            query.update(self._auth_params())
            url = f"{url}?{urllib.parse.urlencode(_flatten(query))}"
        elif multipart:
            field_name, file_path = multipart
            boundary = f"----fbtoolkit{uuid.uuid4().hex}"
            fields = dict(params)
            fields.update(self._auth_params())
            body = _encode_multipart(fields, field_name, Path(file_path), boundary)
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        else:
            fields = dict(params)
            fields.update(self._auth_params())
            body = urllib.parse.urlencode(_flatten(fields)).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"

        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.settings.timeout) as resp:
                for header in ("x-app-usage", "x-business-use-case-usage"):
                    raw_usage = resp.headers.get(header)
                    if raw_usage:
                        try:
                            self.last_usage[header] = json.loads(raw_usage)
                        except json.JSONDecodeError:
                            self.last_usage[header] = raw_usage
                text = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(text).get("error", {})
            except json.JSONDecodeError:
                payload = {}
            fb_code = payload.get("code")
            fb_subcode = payload.get("error_subcode")
            detail = (
                payload.get("error_user_msg")
                or payload.get("message")
                or (text[:300] if text else f"HTTP {exc.code}")
            )
            if payload.get("error_user_title"):
                detail = f"{payload['error_user_title']}：{detail}"
            raise GraphAPIError(
                detail,
                code=fb_code,
                subcode=fb_subcode,
                details=payload,
                info=classify(fb_code, detail, fb_subcode),
            ) from exc
        except urllib.error.URLError as exc:
            raise GraphAPIError(
                f"network error: {exc.reason}",
                info=ClassifiedError(NETWORK, "网络连接失败", "请检查本机网络或代理后重试", True),
            ) from exc

        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise GraphAPIError(
                f"non-JSON response: {text[:300]}",
                info=ClassifiedError(AUTH if "oauth" in text.lower() else "UNKNOWN",
                                     "响应格式异常", "检查 API 版本与代理设置后重试", False),
            ) from exc

    def paged_get(self, path: str, params: dict[str, Any] | None = None,
                  max_pages: int = 20) -> list[dict[str, Any]]:
        """Follow `paging.cursors.after` until exhausted (bounded)."""
        params = dict(params or {})
        if not self.live:
            self._request("GET", path, params)
            return []
        items: list[dict[str, Any]] = []
        for _ in range(max(1, max_pages)):
            raw = self._request("GET", path, params)
            if not isinstance(raw, dict):
                break
            items.extend(raw.get("data") or [])
            paging = raw.get("paging") or {}
            after = (paging.get("cursors") or {}).get("after")
            if not after or not paging.get("next"):
                break
            params = dict(params)
            params["after"] = after
        return items

    # ---- generic helpers -------------------------------------------
    def api_get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", path, params or {})

    def api_post(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("POST", path, params or {})

    def api_delete(self, path: str) -> Any:
        return self._request("DELETE", path, {})

    # ---- reads ------------------------------------------------------
    def get_me(self) -> dict[str, Any]:
        return self._request("GET", "/me", {"fields": "id,name"})

    def list_accounts(self) -> dict[str, Any]:
        return self._request("GET", "/me/adaccounts", {"fields": "id,name,account_status", "limit": 100})

    def get_pages(self) -> dict[str, Any]:
        return self._request("GET", "/me/accounts", {"fields": "id,name,category", "limit": 100})

    def get_permissions(self) -> dict[str, Any]:
        return self._request("GET", "/me/permissions", {})

    def debug_token(self, input_token: str | None = None) -> dict[str, Any]:
        return self._request("GET", "/debug_token",
                             {"input_token": input_token or self.settings.access_token})

    def get_entity(self, entity_id: str, fields: str | None = None) -> dict[str, Any]:
        return self._request("GET", f"/{entity_id}", {"fields": fields} if fields else {})

    def search(self, query: str, *, type_: str = "adaccount", limit: int = 25) -> dict[str, Any]:
        return self._request("GET", "/search", {"q": query, "type": type_, "limit": limit})

    def search_ads_archive(self, params: dict[str, Any]) -> dict[str, Any]:
        """Ad Library API search (`/ads_archive`); requires its own access terms."""
        return self._request("GET", "/ads_archive", params)

    def list_campaigns(self, account_id: str, *,
                       fields: str = "id,name,status,objective,daily_budget,lifetime_budget,created_time",
                       limit: int = 200, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        extra = {"fields": fields, "limit": limit, **(params or {})}
        return self.paged_get(f"/{account_id}/campaigns", extra)

    def list_adsets(self, account_id: str, *,
                    fields: str = "id,name,status,campaign_id,daily_budget,optimization_goal,created_time",
                    limit: int = 200, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        extra = {"fields": fields, "limit": limit, **(params or {})}
        return self.paged_get(f"/{account_id}/adsets", extra)

    def list_ads(self, account_id: str, *,
                 fields: str = "id,name,status,adset_id,campaign_id,creative{id},created_time",
                 limit: int = 200, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        extra = {"fields": fields, "limit": limit, **(params or {})}
        return self.paged_get(f"/{account_id}/ads", extra)

    def get_custom_audiences(self, account_id: str, *, limit: int = 200) -> list[dict[str, Any]]:
        """Read-only list of custom/lookalike audiences owned by or shared with the ad account."""
        fields = ("id,name,subtype,description,delivery_status,approximate_count_lower_bound,"
                  "approximate_count_upper_bound,time_created,time_updated")
        return self.paged_get(f"/{account_id}/customaudiences", {"fields": fields, "limit": limit})

    def get_ad_account(self, account_id: str, *,
                       fields: str = "id,name,account_status,currency,timezone_name") -> dict[str, Any]:
        """Read-only lookup of one ad account (used for add-account self-check)."""
        return self._request("GET", f"/{account_id}", {"fields": fields})

    def get_object(self, object_id: str, *, fields: str = "id,name") -> dict[str, Any]:
        """Read-only lookup of a single Graph object such as a Page."""
        return self._request("GET", f"/{object_id}", {"fields": fields})

    def get_dataset_quality(self, dataset_id: str, fields: str,
                            agent_name: str | None = None) -> dict[str, Any]:
        """READ-ONLY Dataset Quality API probe (EMQ / coverage / dedup / freshness)."""
        return self._request("GET", "/dataset_quality", {
            "dataset_id": dataset_id, "fields": fields, "agent_name": agent_name,
        })

    def targeting_search(self, class_: str, query: str = "", *, limit: int = 20) -> dict[str, Any]:
        """Read-only detail-targeting search (`/search?type=adTargetingCategory`)."""
        params: dict[str, Any] = {"type": "adTargetingCategory", "class": class_, "limit": limit}
        if query:
            params["q"] = query
        return self._request("GET", "/search", params)

    # ---- writes -----------------------------------------------------
    def create_campaign(self, account_id: str, payload: dict) -> dict:
        return self._request("POST", f"/{account_id}/campaigns", payload)

    def create_adset(self, account_id: str, payload: dict) -> dict:
        return self._request("POST", f"/{account_id}/adsets", payload)

    def upload_image(self, account_id: str, file_path: str) -> dict:
        return self._request("POST", f"/{account_id}/adimages", {}, multipart=("filename", file_path))

    def upload_video(self, account_id: str, file_path: str) -> dict:
        return self._request("POST", f"/{account_id}/advideos", {}, multipart=("source", file_path))

    def create_creative(self, account_id: str, payload: dict) -> dict:
        return self._request("POST", f"/{account_id}/adcreatives", payload)

    def create_ad(self, account_id: str, payload: dict) -> dict:
        return self._request("POST", f"/{account_id}/ads", payload)

    def get_video_thumbnail(self, video_id: str) -> dict:
        return self._request("GET", f"/{video_id}", {"fields": "picture,thumbnail_url"})

    def get_video_status(self, video_id: str) -> dict[str, Any]:
        raw = self._request("GET", f"/{video_id}", {"fields": "status"})
        if isinstance(raw, dict) and raw.get("dry_run"):
            return {"video_status": "ready", "dry_run": True}
        status = raw.get("status") if isinstance(raw, dict) else None
        value = (status or {}).get("video_status") if isinstance(status, dict) else None
        return {"video_status": value or raw.get("video_status") or "unknown", "raw": raw}

    # ---- management & insights -------------------------------------
    def update_status(self, entity_id: str, status: str) -> dict:
        return self._request("POST", f"/{entity_id}", {"status": status})

    def update_budget(self, entity_id: str, daily_budget: int) -> dict:
        return self._request("POST", f"/{entity_id}", {"daily_budget": int(daily_budget)})

    def update_entity(self, entity_id: str, params: dict[str, Any]) -> dict:
        return self._request("POST", f"/{entity_id}", params)

    def delete_entity(self, entity_id: str) -> dict:
        return self._request("DELETE", f"/{entity_id}", {})

    def copy_entity(self, entity_id: str, *, deep_copy: bool = False,
                    status_option: str = "PAUSED",
                    rename_options: dict | None = None,
                    extra: dict | None = None) -> dict:
        params: dict[str, Any] = {"deep_copy": deep_copy, "status_option": status_option}
        if rename_options:
            params["rename_options"] = rename_options
        params.update(extra or {})
        return self._request("POST", f"/{entity_id}/copies", params)

    def get_ad_preview(self, ad_id: str, ad_format: str = "DESKTOP_FEED_STANDARD") -> dict:
        return self._request("GET", f"/{ad_id}/previews", {"ad_format": ad_format})

    def get_insights(self, account_id: str, *, since: str, until: str,
                     level: str = "campaign", limit: int = 500,
                     breakdowns: list[str] | None = None,
                     extra_params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Fetch daily insights for one ad account with automatic paging."""
        params: dict[str, Any] = {
            "level": level,
            "time_range": json.dumps({"since": since, "until": until}),
            "time_increment": 1,
            "limit": limit,
            "fields": "campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,spend,"
                      "impressions,reach,frequency,clicks,ctr,cpc,cpm,actions,action_values,account_currency",
        }
        if breakdowns:
            params["breakdowns"] = ",".join(breakdowns)
        if extra_params:
            params.update(extra_params)
        items = self.paged_get(f"/{account_id}/insights", params)
        rows: list[dict[str, Any]] = []
        for item in items:
            date = (item.get("date_start") or "")[:10]
            entity_id = item.get(f"{level}_id") or ""
            entity_name = item.get(f"{level}_name") or ""
            parent_id = ""
            if level == "adset":
                parent_id = item.get("campaign_id") or ""
            elif level == "ad":
                parent_id = item.get("adset_id") or ""
            conversions = _sum_action(item.get("actions"), ("purchase", "offsite_conversion"))
            revenue = _sum_action(item.get("action_values"), ("purchase", "offsite_conversion"))
            rows.append({
                "account_id": account_id, "date": date, "level": level,
                "entity_id": entity_id, "entity_name": entity_name, "parent_id": parent_id,
                "spend": float(item.get("spend") or 0), "impressions": int(item.get("impressions") or 0),
                "reach": int(item.get("reach") or 0),
                "frequency": float(item.get("frequency") or 0) or
                             (int(item.get("impressions") or 0) / int(item.get("reach") or 0)
                              if item.get("reach") else 0),
                "cpm": float(item.get("cpm") or 0) or
                       (float(item.get("spend") or 0) * 1000 / int(item.get("impressions") or 0)
                        if item.get("impressions") else 0),
                "clicks": int(item.get("clicks") or 0), "conversions": conversions,
                "revenue": revenue, "currency": item.get("account_currency") or "USD",
            })
        return rows

    # ---- async insights (large accounts) ---------------------------
    def request_insights_report(self, account_id: str, *, since: str, until: str,
                                level: str = "campaign",
                                fields: str | None = None) -> dict[str, Any]:
        params = {
            "level": level,
            "time_range": json.dumps({"since": since, "until": until}),
            "time_increment": 1,
            "fields": fields or "campaign_id,campaign_name,adset_id,adset_name,ad_id,ad_name,spend,"
                                "impressions,clicks,ctr,cpc,cpm,actions,action_values,account_currency",
        }
        return self._request("POST", f"/{account_id}/insights", params)

    def get_insights_report(self, report_run_id: str) -> dict[str, Any]:
        return self._request("GET", f"/{report_run_id}",
                             {"fields": "async_status,async_percent_completion,account_id"})

    def get_insights_report_rows(self, report_run_id: str) -> list[dict[str, Any]]:
        return self.paged_get(f"/{report_run_id}/insights", {"limit": 500})

    # ---- batch ------------------------------------------------------
    def batch(self, requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Graph batch API. Each call still counts toward rate limits."""
        if not self.live:
            self.calls.append(Call("POST", "/", {"batch": len(requests)}))
            return [{"code": 200, "body": {"dry_run": True, "index": i}} for i in range(len(requests))]
        raw = self._request("POST", "/", {"batch": requests})
        out: list[dict[str, Any]] = []
        for item in raw if isinstance(raw, list) else []:
            body = item.get("body")
            try:
                body = json.loads(body) if isinstance(body, str) else body
            except json.JSONDecodeError:
                pass
            out.append({"code": item.get("code"), "body": body})
        return out


def _sum_action(actions: Any, keywords: tuple[str, ...]) -> float:
    total = 0.0
    for act in actions or []:
        if not isinstance(act, dict):
            continue
        kind = str(act.get("action_type") or "")
        if any(k in kind for k in keywords):
            try:
                total += float(act.get("value") or 0)
            except (TypeError, ValueError):
                continue
    return total


def _flatten(fields: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for key, value in fields.items():
        if isinstance(value, (dict, list, tuple)):
            out.append((key, json.dumps(value, separators=(",", ":"), ensure_ascii=False)))
        elif isinstance(value, bool):
            out.append((key, "true" if value else "false"))
        else:
            out.append((key, str(value)))
    return out


def _encode_multipart(
    fields: dict[str, Any], file_field: str, path: Path, boundary: str
) -> bytes:
    if not path.is_file():
        raise GraphAPIError(f"asset not found: {path}")
    chunks: list[bytes] = []
    for key, value in _flatten(fields):
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n".encode()
            + value.encode("utf-8")
            + b"\r\n"
        )
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    chunks.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; "
        f"filename=\"{path.name}\"\r\nContent-Type: {mime}\r\n\r\n".encode()
    )
    chunks.append(path.read_bytes())
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks)


def make_client(settings: Settings, *, live: bool = False):
    """Build the Graph client for the configured backend.

    `rest` (default) uses the stdlib client; `sdk` uses the optional
    `facebook_business` package for live calls and falls back to REST for
    dry-runs so previews behave identically.
    """
    backend = (getattr(settings, "api_backend", "rest") or "rest").lower()
    if backend not in ("rest", "sdk"):
        raise ValueError(f"不支持的 api_backend: {backend}")
    if live and backend == "sdk":
        from .sdk_bridge import SdkGraphClient
        return SdkGraphClient(settings, live=True)
    return GraphClient(settings, live=live)
