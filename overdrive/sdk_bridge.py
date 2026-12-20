"""Optional adapter backed by the official Meta Business SDK (`facebook-business`).

It subclasses the stdlib GraphClient so dry-runs, previews and rarely used
endpoints keep working identically; when `api_backend="sdk"` and live=True,
core create/upload/update/insights calls go through the official SDK objects.

Install with:  pip install facebook-business
If the package is missing, constructing this class raises ImportError with a
clear hint; nothing else in the toolkit depends on it.
"""
from __future__ import annotations

import json
from typing import Any

from .client import GraphAPIError, GraphClient, _sum_action
from .config import Settings
from .errors import classify

INSIGHT_FIELDS = [
    "campaign_id", "campaign_name", "adset_id", "adset_name", "ad_id", "ad_name",
    "spend", "impressions", "clicks", "ctr", "cpc", "cpm", "actions", "action_values",
    "account_currency",
]


def _to_dict(obj: Any) -> dict[str, Any]:
    if hasattr(obj, "export_all_data"):
        data = obj.export_all_data()
        return data if isinstance(data, dict) else {"value": data}
    if isinstance(obj, dict):
        return obj
    try:
        return dict(obj)
    except Exception:
        return {"value": obj}


class SdkGraphClient(GraphClient):
    backend = "sdk"

    def __init__(self, settings: Settings, *, live: bool = True):
        super().__init__(settings, live=live)
        try:
            from facebook_business.api import FacebookAdsApi
        except ImportError as exc:  # optional dependency
            raise ImportError(
                "facebook-business 未安装：先执行 pip install facebook-business，"
                "或把 api_backend 改回 rest（内置 REST 客户端）"
            ) from exc
        self._FacebookAdsApi = FacebookAdsApi
        kwargs: dict[str, Any] = {"access_token": settings.access_token,
                                  "api_version": settings.api_version}
        if settings.app_id:
            kwargs["app_id"] = settings.app_id
        if settings.app_secret:
            kwargs["app_secret"] = settings.app_secret
        self._wrap(lambda: FacebookAdsApi.init(**kwargs))

    # ---- helpers --------------------------------------------------
    def _wrap(self, fn):
        try:
            return fn()
        except GraphAPIError:
            raise
        except Exception as exc:  # normalise SDK errors to our classified type
            code = getattr(exc, "code", None)
            if not isinstance(code, int):
                try:
                    code = int(exc.api_error_code())
                except Exception:
                    code = None
            message = str(getattr(exc, "api_error_message", None) or exc)
            raise GraphAPIError(message, code=code, info=classify(code, message)) from exc

    def _account(self, account_id: str):
        from facebook_business.adobjects.adaccount import AdAccount
        return AdAccount(account_id)

    # ---- reads ------------------------------------------------------
    def get_me(self) -> dict[str, Any]:
        from facebook_business.adobjects.user import User
        return _to_dict(self._wrap(lambda: User(fbid="me").api_get(fields=["id", "name"])))

    def list_accounts(self) -> dict[str, Any]:
        from facebook_business.adobjects.user import User
        rows = self._wrap(lambda: User(fbid="me").get_ad_accounts(
            fields=["id", "name", "account_status"], limit=100))
        return {"data": [_to_dict(r) for r in rows]}

    # ---- writes -----------------------------------------------------
    def create_campaign(self, account_id: str, payload: dict) -> dict:
        return _to_dict(self._wrap(lambda: self._account(account_id).create_campaign(params=payload)))

    def create_adset(self, account_id: str, payload: dict) -> dict:
        return _to_dict(self._wrap(lambda: self._account(account_id).create_ad_set(params=payload)))

    def create_creative(self, account_id: str, payload: dict) -> dict:
        return _to_dict(self._wrap(lambda: self._account(account_id).create_ad_creative(params=payload)))

    def create_ad(self, account_id: str, payload: dict) -> dict:
        return _to_dict(self._wrap(lambda: self._account(account_id).create_ad(params=payload)))

    def upload_image(self, account_id: str, file_path: str) -> dict:
        from facebook_business.adobjects.adimage import AdImage

        def run():
            image = AdImage(parent_id=account_id)
            image[AdImage.Field.filename] = file_path
            image.remote_create()
            return _to_dict(image)

        data = self._wrap(run)
        digest = data.get("hash") or data.get("id")
        return {"images": {str(digest): {"hash": digest}}, "id": digest, **data}

    def upload_video(self, account_id: str, file_path: str) -> dict:
        from facebook_business.adobjects.advideo import AdVideo

        def run():
            video = AdVideo(parent_id=account_id)
            video[AdVideo.Field.filepath] = file_path
            video.remote_create()
            return _to_dict(video)

        data = self._wrap(run)
        return {"id": data.get("id"), **data}

    def get_video_status(self, video_id: str) -> dict[str, Any]:
        from facebook_business.adobjects.advideo import AdVideo
        data = _to_dict(self._wrap(lambda: AdVideo(video_id).api_get(fields=["status"])))
        status = data.get("status")
        value = status.get("video_status") if isinstance(status, dict) else None
        return {"video_status": value or "unknown", "raw": data}

    def get_video_thumbnail(self, video_id: str) -> dict:
        from facebook_business.adobjects.advideo import AdVideo
        return _to_dict(self._wrap(lambda: AdVideo(video_id).api_get(
            fields=["picture", "thumbnail_url"])))

    # ---- updates ----------------------------------------------------
    def update_entity(self, entity_id: str, params: dict[str, Any]) -> dict:
        from facebook_business.adobjects.abstractcrudobject import AbstractCrudObject
        return _to_dict(self._wrap(lambda: AbstractCrudObject(entity_id).api_update(params=params)))

    def update_status(self, entity_id: str, status: str) -> dict:
        return self.update_entity(entity_id, {"status": status})

    def update_budget(self, entity_id: str, daily_budget: int) -> dict:
        return self.update_entity(entity_id, {"daily_budget": int(daily_budget)})

    # ---- insights ---------------------------------------------------
    def get_insights(self, account_id: str, *, since: str, until: str,
                     level: str = "campaign", limit: int = 500,
                     breakdowns: list[str] | None = None,
                     extra_params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "level": level,
            "time_range": {"since": since, "until": until},
            "time_increment": 1,
            "limit": limit,
        }
        if breakdowns:
            params["breakdowns"] = ",".join(breakdowns)
        if extra_params:
            params.update(extra_params)

        def run():
            cursor = self._account(account_id).get_insights(fields=INSIGHT_FIELDS, params=params)
            return [_to_dict(item) for item in cursor]

        items = self._wrap(run)
        rows: list[dict[str, Any]] = []
        for item in items:
            date = (item.get("date_start") or "")[:10]
            parent_id = ""
            if level == "adset":
                parent_id = item.get("campaign_id") or ""
            elif level == "ad":
                parent_id = item.get("adset_id") or ""
            rows.append({
                "account_id": account_id, "date": date, "level": level,
                "entity_id": item.get(f"{level}_id") or "",
                "entity_name": item.get(f"{level}_name") or "",
                "parent_id": parent_id,
                "spend": float(item.get("spend") or 0),
                "impressions": int(item.get("impressions") or 0),
                "clicks": int(item.get("clicks") or 0),
                "conversions": _sum_action(item.get("actions"), ("purchase", "offsite_conversion")),
                "revenue": _sum_action(item.get("action_values"), ("purchase", "offsite_conversion")),
                "currency": item.get("account_currency") or "USD",
            })
        return rows

    def batch(self, requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # SDK batch objects are stateful; delegate to the REST transport for parity.
        return super().batch(requests)


def sdk_available() -> bool:
    try:
        import facebook_business  # noqa: F401
        return True
    except Exception:
        return False
