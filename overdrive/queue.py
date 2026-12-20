"""Two-level task queue: campaigns run with one limit, ad units with another.

Observed design idea (two bounded queues) is reimplemented independently with
stdlib threads. Nothing here calls any service except the operator's own
Graph API client.
"""
from __future__ import annotations

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import adapters, specs
from .client import GraphClient
from .config import Settings


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Ledger:
    def __init__(self, directory: str, *, enabled: bool = True):
        self.path: Path | None = None
        if enabled:
            out = Path(directory)
            out.mkdir(parents=True, exist_ok=True)
            self.path = out / f"run_{time.strftime('%Y%m%d_%H%M%S')}.jsonl"

    def write(self, record: dict[str, Any]) -> None:
        if self.path:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")


@dataclass
class UnitPlan:
    index: int
    adset_index: int
    asset: dict | None
    creative: dict
    adset: dict
    ad: dict


@dataclass
class TaskPlan:
    name: str
    account_id: str
    campaign: dict | None
    units: list[UnitPlan] = field(default_factory=list)
    existing_campaign_id: str | None = None


@dataclass
class AdapterPlan:
    """Dry-run plan for a non-Meta channel: ordered documented API requests."""
    name: str
    account_id: str
    platform: str
    steps: list[dict[str, Any]] = field(default_factory=list)
    campaign: dict | None = None
    units: list[UnitPlan] = field(default_factory=list)
    existing_campaign_id: str | None = None


# ---------------------------------------------------------------------------
# Rich (five-section form) plan builder
# ---------------------------------------------------------------------------

def _position_map(targeting: dict) -> dict[str, list[str]]:
    positions = targeting.get("positions") or {}
    excluded = targeting.get("excluded_positions") or {}
    out: dict[str, list[str]] = {}
    for platform, values in positions.items():
        blocked = set(excluded.get(platform) or [])
        kept = [v for v in values if v not in blocked]
        if kept:
            out[platform] = kept
    return out


def _id_list(rows: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows or []:
        if isinstance(row, dict):
            raw_id, name = row.get("id"), row.get("name")
        else:
            raw_id, name = row, None
        raw_id = str(raw_id if raw_id is not None else "").strip()
        if not raw_id:
            continue
        item: dict[str, Any] = {"id": int(raw_id) if raw_id.isdigit() else raw_id}
        if name:
            item["name"] = str(name)
        out.append(item)
    return out


def _rich_targeting(task: dict) -> dict[str, Any]:
    t = task.get("targeting") or {}
    countries = list(t.get("countries") or [])
    targeting: dict[str, Any] = {"geo_locations": {"countries": countries}}

    excluded_countries = [str(c).upper() for c in (t.get("excluded_countries") or []) if str(c).strip()]
    if excluded_countries:
        targeting["excluded_geo_locations"] = {"countries": excluded_countries}

    device = t.get("device_platforms") or "all"
    if device in ("mobile", "desktop"):
        targeting["device_platforms"] = [device]

    user_os = t.get("user_os") or "all"
    if user_os in ("Android", "iOS"):
        targeting["user_os"] = [user_os]

    age = t.get("age_range") or [18, 65]
    targeting["age_min"] = int(age[0])
    targeting["age_max"] = int(age[1])

    gender = str(t.get("gender") or "all")
    if gender in ("1", "2"):
        targeting["genders"] = [int(gender)]

    locales = [int(x) for x in (t.get("locales") or []) if str(x).isdigit()]
    if locales:
        targeting["locales"] = locales

    platforms = list(t.get("publisher_platforms") or [])
    pos = _position_map(t)
    if platforms:
        targeting["publisher_platforms"] = platforms
    elif pos:
        targeting["publisher_platforms"] = list(pos)
    for platform, values in pos.items():
        targeting[f"{platform}_positions"] = values

    custom = _id_list(t.get("custom_audiences"))
    if custom:
        targeting["custom_audiences"] = [{"id": x["id"]} for x in custom]
    excluded_custom = _id_list(t.get("excluded_custom_audiences"))
    if excluded_custom:
        targeting["excluded_custom_audiences"] = [{"id": x["id"]} for x in excluded_custom]

    for key in ("interests", "behaviors"):
        rows = _id_list(t.get(key))
        if rows:
            targeting[key] = rows

    advantage = str(t.get("advantage_audience") or "").strip().lower()
    if advantage in ("on", "off"):
        targeting["targeting_automation"] = {"advantage_audience": 1 if advantage == "on" else 0}
    return targeting


def _promoted_object(opt: dict) -> dict[str, Any] | None:
    pixel_id = str(opt.get("pixel_id") or "").strip()
    if not pixel_id:
        return None
    event = opt.get("conversion_event") or "PURCHASE"
    promoted: dict[str, Any] = {"pixel_id": pixel_id}
    if event == "OTHER":
        custom = str(opt.get("custom_event_name") or "").strip()
        if custom:
            promoted["custom_event_str"] = custom
    else:
        promoted["custom_event_type"] = event
    return promoted


def _creative_payload(name: str, page_id: str, item: dict) -> dict[str, Any]:
    kind = item.get("type") or "image"
    cta = item.get("call_to_action") or ""
    if cta == "NO_BUTTON":
        cta = ""
    link = item.get("link") or ""
    cta_value = {"link": link} if link else {}
    action = {"type": cta, "value": cta_value} if cta else None
    base_name = f"{name}-creative"

    if kind == "post":
        post_id = str(item.get("post_id") or "")
        story_id = post_id if "_" in post_id else f"{page_id}_{post_id}"
        payload: dict[str, Any] = {"name": base_name, "object_story_id": story_id}
        if item.get("url_tags"):
            payload["url_tags"] = item["url_tags"]
        return payload

    story: dict[str, Any] = {"page_id": page_id}
    if item.get("instagram_user_id"):
        story["instagram_user_id"] = str(item["instagram_user_id"])
    if kind == "video":
        video_data: dict[str, Any] = {
            "message": item.get("message"),
            "title": item.get("headline"),
            "description": item.get("description"),
            "call_to_action": action,
        }
        if item.get("video_id"):
            video_data["video_id"] = item["video_id"]
        story["video_data"] = {k: v for k, v in video_data.items() if v not in (None, "")}
    else:
        link_data: dict[str, Any] = {
            "message": item.get("message"),
            "link": link or None,
            "name": item.get("headline"),
            "description": item.get("description"),
            "caption": item.get("display_link"),
            "call_to_action": action,
        }
        if item.get("image_hash"):
            link_data["image_hash"] = item["image_hash"]
        story["link_data"] = {k: v for k, v in link_data.items() if v not in (None, "", {})}

    payload = {"name": base_name, "page_id": page_id, "object_story_spec": story}
    if item.get("url_tags"):
        payload["url_tags"] = item["url_tags"]
    return {k: v for k, v in payload.items() if v not in (None, "")}


def _build_rich_plans(settings: Settings, task: dict, start_index: int) -> list[TaskPlan]:
    name = str(task.get("name") or f"task_{start_index + 1}")
    account_id = str(task.get("account_id") or settings.account_id or "")
    page_id = str(task.get("page_id") or settings.page_id or "")
    status = task.get("status") or "PAUSED"
    series_count = int(task.get("series_count") or 1)
    adset_count = int(task.get("adset_count") or 1)
    budget = task.get("budget") or {}
    opt = task.get("optimization") or {}
    campaign_in = task.get("campaign") or {}
    advertiser = task.get("advertiser") or {}
    creatives_in = task.get("creatives") or []

    targeting_spec = _rich_targeting(task)
    promoted = _promoted_object(opt)
    strategy = budget.get("strategy") or "adset"
    budget_type = budget.get("budget_type") or "daily"
    pacing = budget.get("pacing_type") or "standard"
    perf_goal = opt.get("performance_goal") or "MAXIMIZE_CONVERSIONS"
    optimization_goal = opt.get("optimization_goal") or ("VALUE" if perf_goal == "MAXIMIZE_VALUE" else "OFFSITE_CONVERSIONS")

    base_adset_extra: dict[str, Any] = {}
    if advertiser.get("is_add") and advertiser.get("advertiser_id"):
        base_adset_extra["advertiser_id"] = str(advertiser["advertiser_id"])
    if budget.get("roas_target"):
        base_adset_extra["roas_average_floor"] = int(round(float(budget["roas_target"]) * 10000))
    if opt.get("attribution_spec"):
        base_adset_extra["attribution_spec"] = [dict(x) for x in opt["attribution_spec"]]
    freq = budget.get("frequency_control") or {}
    if freq.get("max_frequency") and freq.get("interval_days"):
        base_adset_extra["frequency_control_specs"] = [{
            "event": "IMPRESSIONS",
            "interval_days": int(freq["interval_days"]),
            "max_frequency": int(freq["max_frequency"]),
            "type": "CAP",
        }]
    if budget.get("adset_schedule"):
        sched = budget["adset_schedule"]
        base_adset_extra["adset_schedule"] = [{
            "days": [int(d) for d in sched.get("days") or []],
            "start_minute": int(sched.get("start_minute") or 0),
            "end_minute": int(sched.get("end_minute") or 0),
        }]
        pacing = "day_parting"  # Graph requires day_parting pacing for ad scheduling

    selection = task.get("campaign_selection") or "new"
    existing_id = str(task.get("campaign_id") or "") if selection == "existing" else None
    base_campaign_name = str(task.get("campaign_name") or name)

    plans: list[TaskPlan] = []
    for s in range(series_count):
        suffix = f"-{s + 1:02d}" if series_count > 1 else ""
        plan_name = f"{name}{suffix}"
        campaign = None
        if selection == "new":
            campaign_extra: dict[str, Any] = {}
            if budget.get("is_adset_budget_sharing_enabled"):
                campaign_extra["is_adset_budget_sharing_enabled"] = True
            campaign = specs.campaign_payload(
                f"{base_campaign_name}{suffix}",
                objective=campaign_in.get("objective") or "OUTCOME_SALES",
                status=status,
                special_ad_categories=campaign_in.get("special_ad_categories"),
                buying_type=campaign_in.get("buying_type") or "AUCTION",
                spend_cap=budget.get("spend_cap") or task.get("spend_cap"),
                extra=campaign_extra,
            )
            if strategy == "campaign" and budget.get("campaign_budget"):
                if budget_type == "lifetime":
                    campaign["lifetime_budget"] = int(budget["campaign_budget"])
                    if budget.get("start_time"):
                        campaign["start_time"] = budget["start_time"]
                    if budget.get("end_time"):
                        campaign["stop_time"] = budget["end_time"]
                else:
                    campaign["daily_budget"] = int(budget["campaign_budget"])

        units: list[UnitPlan] = []
        unit_seq = 0
        for a in range(adset_count):
            adset_suffix = f"{a + 1:02d}"
            adset_extra = dict(base_adset_extra)
            adset_kwargs: dict[str, Any] = {
                "billing_event": task.get("billing_event") or "IMPRESSIONS",
                "optimization_goal": optimization_goal,
                "bid_strategy": budget.get("bid_strategy") or "LOWEST_COST_WITHOUT_CAP",
                "bid_amount": budget.get("bid_amount"),
                "targeting_spec": targeting_spec,
                "promoted_object": promoted,
                "start_time": budget.get("start_time"),
                "end_time": budget.get("end_time"),
                "pacing_type": [pacing],
                "status": status,
                "extra": adset_extra,
            }
            if strategy == "adset":
                if budget_type == "lifetime":
                    adset_kwargs["lifetime_budget"] = int(budget.get("adset_budget") or 0) or None
                else:
                    adset_kwargs["daily_budget"] = int(budget.get("adset_budget") or 0) or None
            adset_kwargs["daily_spend_cap"] = budget.get("adset_spend_limit")
            adset = specs.adset_payload(f"{name}-adset-{adset_suffix}", campaign_id="<campaign_id>", **adset_kwargs)

            for c_index, creative_item in enumerate(creatives_in):
                unit_seq += 1
                kind = creative_item.get("type") or "image"
                asset: dict[str, Any] = {"type": kind}
                if kind == "post":
                    asset["object_story_id"] = creative_item.get("post_id")
                else:
                    if creative_item.get("path"):
                        asset["path"] = creative_item["path"]
                    if creative_item.get("image_hash"):
                        asset["image_hash"] = creative_item["image_hash"]
                    if creative_item.get("video_id"):
                        asset["video_id"] = creative_item["video_id"]
                creative = _creative_payload(f"{name}-{adset_suffix}-{c_index + 1}", page_id, creative_item)
                ad = specs.ad_payload(
                    f"{name}-ad-{adset_suffix}-{c_index + 1}",
                    adset_id="<adset_id>", creative_id="<creative_id>", status=status,
                )
                units.append(UnitPlan(unit_seq, a + 1, asset, creative, dict(adset), ad))

        plans.append(TaskPlan(plan_name, account_id, campaign, units, existing_id))
    return plans


# ---------------------------------------------------------------------------
# Legacy flat plan builder
# ---------------------------------------------------------------------------

def _build_legacy_plan(settings: Settings, task: dict, index: int) -> TaskPlan:
    name = str(task.get("name") or f"task_{index + 1}")
    account_id = task.get("account_id") or settings.account_id
    page_id = str(task.get("page_id") or settings.page_id or "")
    status = task.get("status", "PAUSED")

    campaign = specs.campaign_payload(
        name,
        objective=task.get("objective", "OUTCOME_SALES"),
        status=status,
        special_ad_categories=task.get("special_ad_categories"),
        buying_type=task.get("buying_type"),
        spend_cap=task.get("spend_cap"),
        extra=task.get("campaign"),
    )

    targeting_spec = task.get("targeting")
    if isinstance(targeting_spec, dict) and any(
        k in targeting_spec
        for k in ("countries", "age_min", "age_max", "genders", "device_platforms", "publisher_platforms", "locales")
    ):
        targeting_spec = specs.targeting(**targeting_spec)

    assets = task.get("assets") or []
    count = int(task.get("adset_count") or max(1, len(assets)) or 1)
    units: list[UnitPlan] = []
    for i in range(count):
        suffix = f"{i + 1:02d}"
        asset = assets[i % len(assets)] if assets else None
        creative = specs.creative_payload(
            f"{name}-creative-{suffix}",
            page_id=page_id,
            message=task.get("message"),
            link=task.get("link"),
            image_hash=(asset or {}).get("image_hash") if (asset or {}).get("type") == "image" else None,
            video_id=(asset or {}).get("video_id") if (asset or {}).get("type") == "video" else None,
            caption=task.get("caption"),
            description=task.get("description"),
            call_to_action=task.get("call_to_action"),
            object_story_id=(asset or {}).get("object_story_id"),
            extra=task.get("creative"),
        )
        adset = specs.adset_payload(
            f"{name}-adset-{suffix}",
            campaign_id="<campaign_id>",
            daily_budget=task.get("daily_budget"),
            lifetime_budget=task.get("lifetime_budget"),
            billing_event=task.get("billing_event", "IMPRESSIONS"),
            optimization_goal=task.get("optimization_goal", "OFFSITE_CONVERSIONS"),
            bid_strategy=task.get("bid_strategy", "LOWEST_COST_WITHOUT_CAP"),
            bid_amount=task.get("bid_amount"),
            targeting_spec=targeting_spec or {},
            promoted_object=task.get("promoted_object"),
            start_time=task.get("start_time"),
            end_time=task.get("end_time"),
            pacing_type=task.get("pacing_type"),
            status=status,
            extra=task.get("adset"),
        )
        ad = specs.ad_payload(
            f"{name}-ad-{suffix}",
            adset_id="<adset_id>",
            creative_id="<creative_id>",
            status=status,
            extra=task.get("ad"),
        )
        units.append(UnitPlan(i + 1, i + 1, asset, creative, adset, ad))
    return TaskPlan(name, str(account_id or ""), campaign, units)


def build_plan(settings: Settings, document: dict) -> list[TaskPlan]:
    """Pure function: turn a task document into API payloads, no network."""
    defaults = dict(document.get("defaults") or {})
    tasks = document.get("tasks") or []
    if not isinstance(tasks, list) or not tasks:
        raise ValueError("document must contain a non-empty 'tasks' array")

    plans: list[Any] = []
    for raw in tasks:
        task = {**defaults, **(raw or {})}
        plat = str(task.get("platform") or "facebook")
        if plat != "facebook":
            plans.append(_build_adapter_plan(settings, task, len(plans)))
        elif task.get("creatives"):
            plans.extend(_build_rich_plans(settings, task, len(plans)))
        else:
            plans.append(_build_legacy_plan(settings, task, len(plans)))
    return plans


def _build_adapter_plan(settings: Settings, task: dict, index: int) -> AdapterPlan:
    plat = str(task.get("platform"))
    name = str(task.get("name") or f"task_{index + 1}")
    target = task.get("target") if isinstance(task.get("target"), dict) else {}
    account = str(task.get("account_id") or target.get("account_id") or "")
    built = adapters.build_steps(plat, task.get("values") or {}, account, target)
    return AdapterPlan(name=name, account_id=account, platform=plat,
                       steps=built["steps"],
                       campaign={"summary": built.get("summary"), "api": built.get("api")})


def preflight(plans: list[TaskPlan]) -> list[str]:
    """Human-readable warnings for oversized or risky batches (never blocks)."""
    warnings: list[str] = []
    total = sum(len(p.units) for p in plans)
    if total > 500:
        warnings.append(f"本次共 {total} 个广告单元，数量较大；建议拆分为多个任务分批提交")
    if len(plans) > 20:
        warnings.append(f"本次将创建 {len(plans)} 个系列，建议确认命名前缀与预算配置")
    for p in plans:
        if len(p.units) > 50:
            warnings.append(f"{p.name} 将创建 {len(p.units)} 个广告，超过 50 个，建议核对素材/文案组合数")
            break
    if any(p.existing_campaign_id for p in plans):
        warnings.append("存在「使用现有系列」的任务：新广告会加入当前系列，请确认不会触发系列预算/学习期重置")
    return warnings


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

class UnitCancelled(Exception):
    pass


def _file_md5(path: str) -> str | None:
    try:
        digest = hashlib.md5()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


class TaskRunner:
    def __init__(self, settings: Settings, client: GraphClient, ledger: Ledger | None = None,
                 on_event=None, store=None, should_cancel=None):
        self.settings = settings
        self.client = client
        self.ledger = ledger or Ledger("", enabled=False)
        self.on_event = on_event
        self.store = store
        self.should_cancel = should_cancel or (lambda: False)
        self.records: list[dict[str, Any]] = []

    def _emit(self, event: dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(event)
            except Exception:
                pass

    def _record(self, **fields: Any) -> dict[str, Any]:
        rec = {"at": _now(), **fields}
        self.records.append(rec)
        self.ledger.write(rec)
        return rec

    def _step(self, label: str, payload: dict, fn) -> tuple[str, dict]:
        attempts = max(1, int(getattr(self.settings, "max_attempts", 3) or 1))
        last_exc: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                result = fn()
                self._record(step=label, status="ok", payload=payload, response=result, attempts=attempt)
                return (result.get("id") or f"unknown_{label}", result)
            except Exception as exc:  # retry only classified-retryable errors
                last_exc = exc
                retryable = bool(getattr(exc, "retryable", False))
                if attempt < attempts and retryable:
                    self._record(step=label, status="retrying", payload=payload,
                                 error=str(exc), attempt=attempt)
                    delay = float(getattr(self.settings, "retry_base_delay", 0.5) or 0)
                    if delay > 0:
                        time.sleep(delay * (2 ** (attempt - 1)))
                    continue
                self._record(step=label, status="failed", payload=payload, error=str(exc), attempts=attempt)
                raise
        raise last_exc or RuntimeError(f"{label} failed")

    def _check_cancel(self) -> None:
        if self.should_cancel():
            raise UnitCancelled("任务已取消")

    def _wait_video_ready(self, video_id: str) -> bool:
        if not self.client.live:
            return True
        delays = [None, 0.5, 1, 2, 3, 4, 5, 8, 10, 12]
        checks = 0
        for delay in delays:
            if delay is not None:
                time.sleep(delay)
            checks += 1
            try:
                info = self.client.get_video_status(video_id)
            except Exception as exc:
                self._record(step=f"video_status/{video_id}", status="retrying", error=str(exc), check=checks)
                continue
            status = (info or {}).get("video_status")
            if status in ("ready", "ready_for_publish"):
                self._record(step=f"video_status/{video_id}", status="ok", video_status=status, checks=checks)
                return True
        return False

    def _wait_thumbnail(self, video_id: str) -> str | None:
        if not self.client.live:
            return None
        delays = [0.5, 1, 2, 4, 4, 4, 4, 4, 4]
        for attempt in range(10):
            try:
                thumb = self.client.get_video_thumbnail(video_id)
            except Exception:
                thumb = {}
            picture = thumb.get("picture") or ""
            if ".jpg" in picture:
                return picture
            if attempt < len(delays):
                time.sleep(delays[attempt])
        return None

    def _run_unit(self, plan: TaskPlan, unit: UnitPlan, adset_id: str) -> dict[str, Any]:
        self._check_cancel()
        account = plan.account_id
        asset = dict(unit.asset or {})
        kind = asset.get("type") or "image"

        image_hash = asset.get("image_hash")
        video_id = asset.get("video_id")
        md5 = None
        if asset.get("path"):
            md5 = _file_md5(asset["path"])
            if self.store is not None and md5:
                cached = self.store.cache_get(account, md5, kind)
                if cached:
                    if kind == "video":
                        video_id = cached["remote_id"]
                    else:
                        image_hash = cached["remote_id"]
                    self._record(step=f"{plan.name}/unit{unit.index}/cache_hit", status="ok",
                                 payload={"md5": md5, "kind": kind}, response=cached)

        if asset.get("path") and not (image_hash or video_id):
            label = f"{plan.name}/unit{unit.index}/upload"
            if kind == "video":
                response = self._step(label, {"path": asset["path"]},
                                      lambda: self.client.upload_video(account, asset["path"]))[1]
                video_id = response.get("id") or video_id
                if self.client.live and self.store is not None and md5 and video_id:
                    self.store.cache_put(account, md5, "video", video_id)
            else:
                response = self._step(label, {"path": asset["path"]},
                                      lambda: self.client.upload_image(account, asset["path"]))[1]
                images = response.get("images") or {}
                if isinstance(images, dict) and images:
                    first = next(iter(images.values()), None)
                    image_hash = first.get("hash") if isinstance(first, dict) else None
                else:
                    image_hash = response.get("id")
                if self.client.live and self.store is not None and md5 and image_hash:
                    self.store.cache_put(account, md5, "image", image_hash)

        if kind == "video" and video_id and not self._wait_video_ready(video_id):
            raise RuntimeError(f"视频 {video_id} 处理超时（未返回 ready），请稍后重试该任务")
        self._check_cancel()
        creative = json.loads(json.dumps(unit.creative))
        story = creative.get("object_story_spec")
        if story and kind in ("image", "video"):
            if kind == "video":
                video_data = story.setdefault("video_data", {})
                if video_id:
                    video_data["video_id"] = video_id
                thumb = self._wait_thumbnail(video_id) if video_id else None
                if thumb:
                    video_data["image_url"] = thumb
            else:
                link_data = story.setdefault("link_data", {})
                if image_hash:
                    link_data["image_hash"] = image_hash

        creative_id, _ = self._step(
            f"{plan.name}/unit{unit.index}/creative", creative,
            lambda: self.client.create_creative(account, creative),
        )
        self._check_cancel()

        ad = dict(unit.ad)
        ad["adset_id"] = adset_id
        ad["creative"] = {"creative_id": creative_id}
        ad_id, _ = self._step(
            f"{plan.name}/unit{unit.index}/ad", ad,
            lambda: self.client.create_ad(account, ad),
        )
        return {"unit": unit.index, "adset_index": unit.adset_index,
                "creative_id": creative_id, "adset_id": adset_id, "ad_id": ad_id}

    def _run_group(self, plan: TaskPlan, adset_index: int, units: list[UnitPlan],
                   campaign_id: str) -> dict[str, Any]:
        adset = json.loads(json.dumps(units[0].adset))
        adset["campaign_id"] = campaign_id
        try:
            adset_id, _ = self._step(
                f"{plan.name}/adset{adset_index}", adset,
                lambda: self.client.create_adset(plan.account_id, adset),
            )
        except Exception as exc:
            for unit in units:
                self._record(step=f"{plan.name}/unit{unit.index}/adset", status="failed", error=str(exc))
                self._emit({"type": "unit_failed", "task": plan.name, "unit": unit.index,
                            "error": f"广告组创建失败：{exc}"})
            return {"adset_index": adset_index, "adset_id": None, "units": [],
                    "failures": [{"adset_index": adset_index, "error": str(exc)}]}

        results: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        skipped: list[int] = []
        for unit in units:
            try:
                result = self._run_unit(plan, unit, adset_id)
                results.append(result)
                self._emit({"type": "unit_success", "task": plan.name, "unit": unit.index})
            except UnitCancelled:
                skipped.append(unit.index)
                self._record(step=f"{plan.name}/unit{unit.index}", status="skipped", error="任务已取消")
                self._emit({"type": "unit_skipped", "task": plan.name, "unit": unit.index})
            except Exception as exc:
                failures.append({"unit": unit.index, "error": str(exc)})
                self._record(step=f"{plan.name}/unit{unit.index}", status="failed", error=str(exc))
                self._emit({"type": "unit_failed", "task": plan.name, "unit": unit.index, "error": str(exc)})
        return {"adset_index": adset_index, "adset_id": adset_id, "units": results,
                "failures": failures, "skipped": skipped}

    def _run_adapter_task(self, plan: AdapterPlan) -> dict[str, Any]:
        """Non-Meta channels: dry-run records the planned API requests (no network)."""
        if getattr(self.client, "live", False):
            err = "真实投放执行器尚未联调：该渠道当前支持干跑生成 API 载荷，请关闭 live 运行"
            self._record(step=f"{plan.name}/live_blocked", status="failed", error=err,
                         payload={"platform": plan.platform, "account_id": plan.account_id})
            self._emit({"type": "task_failed", "task": plan.name, "error": err})
            raise RuntimeError(err)
        self._emit({"type": "task_start", "task": plan.name, "units": len(plan.steps)})
        results: list[dict[str, Any]] = []
        for idx, step in enumerate(plan.steps, 1):
            payload = {"platform": plan.platform, "account_id": plan.account_id,
                       "method": step["method"], "url": step["url"],
                       "headers": step.get("headers") or {}, "body": step["body"]}
            self._record(step=f"{plan.name}/{step['id']}", status="ok",
                         payload=payload, response={"dry_run": True, "planned": True})
            results.append({"index": idx, "id": step["id"], "label": step.get("label", ""),
                            "method": step["method"], "url": step["url"],
                            "headers": step.get("headers") or {}, "body": step["body"]})
            self._emit({"type": "unit_success", "task": plan.name, "unit": idx})
        self._emit({"type": "task_done", "task": plan.name})
        return {"task": plan.name, "platform": plan.platform, "campaign_id": None,
                "dry_run": True, "steps": results, "units": [], "failures": [], "skipped": []}

    def _run_task(self, plan: TaskPlan) -> dict[str, Any]:
        if not plan.account_id:
            raise ValueError(f"{plan.name}: account_id missing")
        if isinstance(plan, AdapterPlan):
            return self._run_adapter_task(plan)
        self._emit({"type": "task_start", "task": plan.name, "units": len(plan.units)})
        if self.should_cancel():
            for unit in plan.units:
                self._emit({"type": "unit_skipped", "task": plan.name, "unit": unit.index})
            return {"task": plan.name, "campaign_id": None, "units": [], "failures": [],
                    "skipped": [u.index for u in plan.units]}

        failures: list[dict[str, Any]] = []
        if plan.existing_campaign_id:
            campaign_id = plan.existing_campaign_id
        else:
            try:
                campaign_id, _ = self._step(
                    f"{plan.name}/campaign", plan.campaign or {},
                    lambda: self.client.create_campaign(plan.account_id, plan.campaign or {}),
                )
            except Exception as exc:
                for unit in plan.units:
                    self._emit({"type": "unit_failed", "task": plan.name, "unit": unit.index,
                                "error": f"系列创建失败：{exc}"})
                self._emit({"type": "task_failed", "task": plan.name, "error": str(exc)})
                raise

        groups: dict[int, list[UnitPlan]] = {}
        for unit in plan.units:
            groups.setdefault(unit.adset_index, []).append(unit)

        results: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        skipped: list[int] = []
        with ThreadPoolExecutor(max_workers=max(1, self.settings.sub_task_concurrency)) as pool:
            futures = [pool.submit(self._run_group, plan, idx, group, campaign_id)
                       for idx, group in sorted(groups.items())]
            for future in as_completed(futures):
                try:
                    group_result = future.result()
                except Exception as exc:
                    failures.append({"error": str(exc)})
                    continue
                results.extend(group_result["units"])
                failures.extend(group_result["failures"])
                skipped.extend(group_result.get("skipped") or [])
        results.sort(key=lambda r: r["unit"])
        self._emit({"type": "task_done", "task": plan.name})
        return {"task": plan.name, "campaign_id": campaign_id, "units": results,
                "failures": failures, "skipped": sorted(skipped)}

    def run(self, plans: list[TaskPlan]) -> list[dict[str, Any]]:
        self._record(step="run_start", status="ok", live=self.client.live, tasks=len(plans))
        out: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=max(1, self.settings.task_concurrency)) as pool:
            futures = [pool.submit(self._run_task, plan) for plan in plans]
            for future in as_completed(futures):
                try:
                    out.append(future.result())
                except Exception as exc:
                    out.append({"task": "unknown", "error": str(exc)})
                    self._record(step="task_failed", status="failed", error=str(exc))
        self._record(step="run_end", status="ok", tasks=len(out))
        return out
