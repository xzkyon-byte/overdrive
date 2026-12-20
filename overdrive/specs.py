"""Payload builders for the public Facebook Marketing API.

These are plain dict builders against documented Graph API fields. Every
builder accepts `extra` so operators can pass any field without code changes.
Everything defaults to PAUSED so a run never publishes a live ad by accident.
"""
from __future__ import annotations

from typing import Any


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in data.items() if v is not None and v != "" and v != []}


def targeting(
    *,
    countries: list[str] | None = None,
    age_min: int | None = None,
    age_max: int | None = None,
    genders: list[int] | None = None,
    device_platforms: list[str] | None = None,
    publisher_platforms: list[str] | None = None,
    locales: list[int] | None = None,
    extra: dict | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if countries:
        result["geo_locations"] = {"countries": countries}
    result.update(
        _clean(
            {
                "age_min": age_min,
                "age_max": age_max,
                "genders": genders,
                "device_platforms": device_platforms,
                "publisher_platforms": publisher_platforms,
                "locales": locales,
            }
        )
    )
    if extra:
        result.update(extra)
    return result


def campaign_payload(
    name: str,
    *,
    objective: str = "OUTCOME_SALES",
    status: str = "PAUSED",
    special_ad_categories: list[str] | None = None,
    buying_type: str | None = None,
    spend_cap: int | None = None,
    extra: dict | None = None,
) -> dict[str, Any]:
    data = {
        "name": name,
        "objective": objective,
        "status": status,
        "special_ad_categories": special_ad_categories or [],
        "buying_type": buying_type,
        "spend_cap": spend_cap,
    }
    if extra:
        data.update(extra)
    return _clean(data)


def adset_payload(
    name: str,
    *,
    campaign_id: str,
    daily_budget: int | None = None,
    lifetime_budget: int | None = None,
    daily_spend_cap: int | None = None,
    billing_event: str = "IMPRESSIONS",
    optimization_goal: str = "OFFSITE_CONVERSIONS",
    bid_strategy: str = "LOWEST_COST_WITHOUT_CAP",
    bid_amount: int | None = None,
    targeting_spec: dict | None = None,
    promoted_object: dict | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    pacing_type: list[str] | None = None,
    status: str = "PAUSED",
    extra: dict | None = None,
) -> dict[str, Any]:
    data = {
        "name": name,
        "campaign_id": campaign_id,
        "daily_budget": daily_budget,
        "lifetime_budget": lifetime_budget,
        "daily_spend_cap": daily_spend_cap,
        "billing_event": billing_event,
        "optimization_goal": optimization_goal,
        "bid_strategy": bid_strategy,
        "bid_amount": bid_amount,
        "targeting": targeting_spec or {},
        "promoted_object": promoted_object,
        "start_time": start_time,
        "end_time": end_time,
        "pacing_type": pacing_type,
        "status": status,
    }
    if extra:
        data.update(extra)
    return _clean(data)


def creative_payload(
    name: str,
    *,
    page_id: str,
    message: str | None = None,
    link: str | None = None,
    image_hash: str | None = None,
    image_url: str | None = None,
    video_id: str | None = None,
    caption: str | None = None,
    description: str | None = None,
    call_to_action: dict | None = None,
    object_story_id: str | None = None,
    extra: dict | None = None,
) -> dict[str, Any]:
    if call_to_action == "NO_BUTTON":
        call_to_action = None
    if object_story_id:
        data: dict[str, Any] = {
            "name": name,
            "object_story_id": object_story_id,
        }
    else:
        link_data: dict[str, Any] = _clean(
            {
                "message": message,
                "link": link,
                "image_hash": image_hash,
                "image_url": image_url,
                "video_id": video_id,
                "caption": caption,
                "name": description,
                "call_to_action": call_to_action,
            }
        )
        data = {
            "name": name,
            "page_id": page_id,
            "object_story_spec": {"page_id": page_id, "link_data": link_data},
        }
    if extra:
        data.update(extra)
    return _clean(data)


def ad_payload(
    name: str,
    *,
    adset_id: str,
    creative_id: str,
    status: str = "PAUSED",
    extra: dict | None = None,
) -> dict[str, Any]:
    data = {
        "name": name,
        "adset_id": adset_id,
        "creative": {"creative_id": creative_id},
        "status": status,
    }
    if extra:
        data.update(extra)
    return _clean(data)
