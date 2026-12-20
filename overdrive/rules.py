"""Rule engine: multi-condition inspection with execution guards, dry-run and rollback.

Runs are evaluated against the local insights table. Nothing calls Meta unless
the rule itself is not dry-run and the caller explicitly passes live=True.
2026 upgrade: AND conditions, time windows, target-ref thresholds, notify /
scale-budget actions, CBO cost-condition guard and weekly schedules.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .appstore import LocalStore
from .client import make_client
from .config import Settings, require_live_credentials
from .reports import decorate
from . import targets as target_hub

OPS = {
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    "<": lambda a, b: a < b,
    "==": lambda a, b: a == b,
}
METRICS = ("spend", "impressions", "clicks", "ctr", "cpc", "cpm", "frequency", "reach",
           "cpa", "conversions", "revenue", "roas", "daily_budget", "age_days")
COST_METRICS = {"cpa", "roas", "spend", "cpc", "cpm"}
ACTIONS = ("pause", "enable", "update_budget", "notify", "scale_budget")
WINDOWS = ("latest", "today", "7d")
COST_ACTION_TYPES = {"pause", "enable", "notify"}

# notify channels supported locally. Webhook is a proposal only — no network is
# performed by the rule engine; an external approved dispatcher may consume it.
NOTIFY_CHANNELS = {"console", "file", "webhook"}
NOTIFY_CADENCE = {"instant", "30m", "60m", "3h", "6h"}

DEFAULT_CONFIG = {
    "scope": {"account_id": "", "level": "campaign", "cbo": False},
    "condition": {"metric": "spend", "operator": ">=", "value": 100, "value_ref": ""},
    "conditions": [],
    "guards": {"min_age_min": 0, "min_impressions": 0, "min_conversions": 0,
               "grace_min": 0, "cooldown_min": 0, "max_actions_per_day": 20,
               "min_frequency": 0, "max_daily_budget": 0},
    "action": {"type": "pause", "value": 0, "max_daily_budget": 0,
               "channels": [], "cadence": "instant", "dnd": {"enabled": False,
               "start_hour": 22, "end_hour": 8}, "message": ""},
    "dry_run": True,
    "window": "latest",
    "schedule": {"days": [], "start_hour": 0, "end_hour": 24, "mode": "skip"},
}


def _norm_condition(raw: dict) -> dict:
    cond = {**DEFAULT_CONFIG["condition"], **(raw or {})}
    if cond["metric"] not in METRICS:
        raise ValueError(f"不支持的指标：{cond['metric']}")
    if cond["operator"] not in OPS:
        raise ValueError(f"不支持的运算符：{cond['operator']}")
    if cond.get("value_ref"):
        cond["value_ref"] = str(cond["value_ref"]).strip()
    else:
        try:
            cond["value"] = float(cond.get("value"))
        except (TypeError, ValueError) as exc:
            raise ValueError("阈值必须是数字") from exc
    return cond


def validate_config(cfg: dict) -> dict:
    if not isinstance(cfg, dict):
        raise ValueError("规则配置必须是对象")
    merged = {**DEFAULT_CONFIG, **cfg}
    merged["scope"] = {**DEFAULT_CONFIG["scope"], **(cfg.get("scope") or {})}
    merged["guards"] = {**DEFAULT_CONFIG["guards"], **(cfg.get("guards") or {})}
    merged["action"] = {**DEFAULT_CONFIG["action"], **(cfg.get("action") or {})}
    merged["schedule"] = {**DEFAULT_CONFIG["schedule"], **(cfg.get("schedule") or {})}
    merged["window"] = str(merged.get("window") or "latest")
    if merged["window"] not in WINDOWS:
        raise ValueError("时间窗只能是 latest / today / 7d")

    sched = merged["schedule"]
    days = sched.get("days") or []
    if not isinstance(days, list) or any(int(d) not in range(7) for d in days if str(d).isdigit()):
        raise ValueError("排期星期只能是 0-6 的数组（0=周一）")
    sched["days"] = sorted({int(d) for d in days if str(d).isdigit()})
    try:
        start_h, end_h = int(sched.get("start_hour", 0)), int(sched.get("end_hour", 24))
    except (TypeError, ValueError) as exc:
        raise ValueError("排期小时必须是 0-24 的整数") from exc
    if not (0 <= start_h < end_h <= 24):
        raise ValueError("排期时段必须满足 0 ≤ 开始 < 结束 ≤ 24")
    sched["start_hour"], sched["end_hour"] = start_h, end_h
    if sched.get("mode") not in ("skip", "notify_only"):
        raise ValueError("排期模式只能是 skip / notify_only")

    raw_conditions = cfg.get("conditions")
    if raw_conditions is not None:
        if not isinstance(raw_conditions, list) or not raw_conditions:
            raise ValueError("conditions 必须是非空数组")
        if len(raw_conditions) > 6:
            raise ValueError("单条规则最多 6 个条件")
        merged["conditions"] = [_norm_condition(c) for c in raw_conditions]
        merged["condition"] = dict(merged["conditions"][0])
    else:
        merged["condition"] = _norm_condition(cfg.get("condition") or {})
        merged["conditions"] = [dict(merged["condition"])]

    action = merged["action"]
    if action.get("type") not in ACTIONS:
        raise ValueError("动作只能是 pause / enable / update_budget / notify / scale_budget")
    if action["type"] in ("update_budget", "scale_budget"):
        try:
            value = float(action.get("value") or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError("预算动作需要填写数值") from exc
        if value <= 0:
            raise ValueError("预算动作的数值必须大于 0")
        if action["type"] == "update_budget":
            if float(value) != int(value):
                raise ValueError("update_budget 金额必须是整数（最小货币单位）")
            action["value"] = int(value)
        else:
            action["value"] = value
    for holder in (action, merged["guards"]):
        if holder.get("max_daily_budget") not in (None, ""):
            try:
                holder["max_daily_budget"] = int(float(holder["max_daily_budget"]))
            except (TypeError, ValueError) as exc:
                raise ValueError("预算上限必须是数字") from exc

    # notify 运营化：渠道 + 频控 + 免打扰（本地只生成提案，不实际外发）
    channels = action.get("channels") or []
    if not isinstance(channels, list):
        raise ValueError("通知渠道必须是数组")
    bad_channels = [c for c in channels if c not in NOTIFY_CHANNELS]
    if bad_channels:
        raise ValueError(f"不支持的通知渠道：{', '.join(bad_channels)}（可选 {', '.join(sorted(NOTIFY_CHANNELS))}）")
    action["channels"] = channels
    cadence = str(action.get("cadence") or "instant")
    if cadence not in NOTIFY_CADENCE:
        raise ValueError(f"通知频率只能是 {', '.join(sorted(NOTIFY_CADENCE))}")
    action["cadence"] = cadence
    dnd = {**DEFAULT_CONFIG["action"]["dnd"], **(action.get("dnd") or {})}
    if dnd.get("enabled"):
        try:
            s, e = int(dnd.get("start_hour", 22)), int(dnd.get("end_hour", 8))
        except (TypeError, ValueError) as exc:
            raise ValueError("免打扰时段必须是 0-24 的整数") from exc
        if not (0 <= s <= 24 and 0 <= e <= 24):
            raise ValueError("免打扰时段必须在 0-24 之间")
        dnd["start_hour"], dnd["end_hour"] = s, e
    action["dnd"] = dnd
    action["message"] = str(action.get("message") or "")[:500]

    if merged["scope"].get("cbo") and action["type"] in COST_ACTION_TYPES:
        for cond in merged["conditions"]:
            if cond["metric"] in COST_METRICS:
                raise ValueError(
                    "CBO 战役下不能用成本类条件（CPA/ROAS/花费/CPC/CPM）暂停、启用或通知 ad set/ad；"
                    "请改为作用于 campaign 层、使用非成本条件，或关闭 cbo 标记仅做本地提醒")

    return merged


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value)[:19].replace("T", " "), fmt)
        except ValueError:
            continue
    return None


def _in_schedule(sched: dict, now: datetime) -> bool:
    days = sched.get("days") or []
    if days and now.weekday() not in days:
        return False
    hour = now.hour + now.minute / 60
    return sched.get("start_hour", 0) <= hour < sched.get("end_hour", 24)


_CADENCE_MINUTES = {"instant": 0, "30m": 30, "60m": 60, "3h": 180, "6h": 360}


def _in_dnd(dnd: dict, now: datetime) -> bool:
    if not dnd.get("enabled"):
        return False
    s, e = int(dnd.get("start_hour", 22)), int(dnd.get("end_hour", 8))
    hour = now.hour + now.minute / 60
    if s == e:
        return False
    if s < e:
        return s <= hour < e
    return hour >= s or hour < e  # crosses midnight


def notification_proposal(action: dict, *, target_name: str, metric: str,
                          metric_value: Any, now: datetime, last_sent: str | None) -> dict[str, Any]:
    """Build a notify payload (proposal only). Applies cadence + DND locally."""
    channels = list(action.get("channels") or [])
    cadence = action.get("cadence") or "instant"
    dnd = action.get("dnd") or {}
    message = action.get("message") or f"{target_name} 的 {metric} = {metric_value}"
    suppressed = []
    if _in_dnd(dnd, now):
        suppressed.append("免打扰时段内，通知已抑制")
    minutes = _CADENCE_MINUTES.get(cadence, 0)
    if minutes and last_sent:
        last_dt = _parse_dt(last_sent)
        if last_dt and (now - last_dt) < timedelta(minutes=minutes):
            suppressed.append(f"通知频率 {cadence} 内已发送过")
    return {
        "channels": channels, "cadence": cadence, "dnd": dnd,
        "message": message, "suppressed": suppressed,
        "should_send": not suppressed and bool(channels),
        "note": "本地仅生成通知提案，不实际发送；由人工审批后的外部投递器消费" if not suppressed
                else "；".join(suppressed),
    }


def _aggregate_targets(store: LocalStore, cfg: dict, now: datetime) -> list[dict]:
    scope = cfg["scope"]
    rows = store.insights(account_id=scope.get("account_id") or None,
                          level=scope.get("level") or "campaign")
    if not rows:
        return []
    window = cfg.get("window", "latest")
    if window == "latest":
        latest = max(r["date"] for r in rows)
        rows = [r for r in rows if r["date"] == latest]
    elif window == "today":
        today = now.strftime("%Y-%m-%d")
        rows = [r for r in rows if r["date"] == today]
    else:
        start = (now.date() - timedelta(days=6)).isoformat()
        rows = [r for r in rows if start <= r["date"] <= now.strftime("%Y-%m-%d")]
    buckets: dict[tuple[str, str], dict] = {}
    for row in rows:
        key = (row["account_id"], row["entity_id"])
        bucket = buckets.setdefault(key, {
            "account_id": row["account_id"], "entity_id": row["entity_id"],
            "entity_name": row.get("entity_name") or row["entity_id"],
            "level": row.get("level", "campaign"),
            "spend": 0.0, "impressions": 0, "clicks": 0, "conversions": 0.0, "revenue": 0.0,
            "reach": 0, "entity_created_at": row.get("entity_created_at"),
        })
        for f in ("spend", "impressions", "clicks", "conversions", "revenue"):
            bucket[f] += float(row.get(f) or 0)
        bucket["reach"] += int(row.get("reach") or 0)
        bucket["entity_created_at"] = bucket["entity_created_at"] or row.get("entity_created_at")
    out = []
    for b in buckets.values():
        d = decorate(b)
        created = _parse_dt(b.get("entity_created_at"))
        d["age_days"] = round((now - created).total_seconds() / 86400, 2) if created else None
        out.append(d)
    return out


def _resolve_conditions(store: LocalStore, cfg: dict, account_id: str) -> tuple[list[dict], list[str]]:
    goal = store.get_goal(account_id) or {}
    goal_cfg = goal.get("config")
    resolved, issues = [], []
    for cond in cfg["conditions"]:
        c = dict(cond)
        if c.get("value_ref"):
            r = target_hub.resolve_threshold(c, goal_cfg)
            if not r["available"]:
                issues.append(f"条件 {c['metric']} 的阈值引用 {c['value_ref']} 无法解析："
                              f"{r.get('reason') or '未配置投放目标'}")
                continue
            c["value"] = float(r["value"])
        else:
            c["value"] = float(c["value"])
        resolved.append(c)
    return resolved, issues


def evaluate_rule(store: LocalStore, rule: dict, settings: Settings, *, live: bool = False,
                  now: datetime | None = None) -> dict[str, Any]:
    cfg = validate_config(rule.get("config") or {})
    now = now or datetime.now()
    sched = cfg["schedule"]
    in_window = _in_schedule(sched, now)
    forced_notify = (not in_window and sched["mode"] == "notify_only")
    if not in_window and sched["mode"] == "skip":
        return {
            "rule_id": rule["id"], "rule_name": rule.get("name", ""),
            "runs": [], "skipped": [], "issues": [],
            "scheduled_out": True, "dry_run": bool(cfg.get("dry_run", True)),
            "condition": cfg["condition"], "conditions": cfg["conditions"], "window": cfg["window"],
            "schedule": sched,
            "action": {"type": cfg["action"].get("type"), "value": cfg["action"].get("value")},
            "summary": {"evaluated": 0, "matched": 0, "acted": 0, "skipped": 0, "unresolved": 0},
        }
    targets = _aggregate_targets(store, cfg, now)
    conditions, issues = _resolve_conditions(store, cfg, cfg["scope"].get("account_id") or "")
    guards = cfg["guards"]
    action = cfg["action"]
    rule_dry = bool(cfg.get("dry_run", True))
    runs: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    today = now.strftime("%Y-%m-%d")
    actions_today = store.count_rule_actions_today(rule["id"], today)
    max_actions = int(guards.get("max_actions_per_day") or 0)
    cap = int(guards.get("max_daily_budget") or action.get("max_daily_budget") or 0)

    effective_action = "notify" if forced_notify else action["type"]
    client = None
    if not rule_dry and effective_action != "notify":
        if live:
            require_live_credentials(settings)
        client = make_client(settings, live=live)

    primary = conditions[0]["metric"] if conditions else cfg["condition"]["metric"]
    # 红线：阈值引用全部无法解析时，条件为空 = 不能匹配任何对象（不能退化为"无条件通过"）
    if cfg["conditions"] and not conditions:
        return {
            "rule_id": rule["id"], "rule_name": rule.get("name", ""),
            "runs": [], "skipped": [], "issues": issues, "dry_run": rule_dry,
            "condition": cfg["condition"], "conditions": cfg["conditions"], "window": cfg["window"],
            "schedule": sched,
            "action": {"type": effective_action, "value": action.get("value")},
            "summary": {"evaluated": len(targets), "matched": 0, "acted": 0,
                        "skipped": 0, "unresolved": len(issues)},
        }
    for target in targets:
        def skip(reason: str) -> None:
            skipped.append({"target_id": target["entity_id"], "target_name": target["entity_name"],
                            "metric": primary, "reason": reason})

        unmet = []
        for cond in conditions:
            value = target.get(cond["metric"])
            if value is None:
                unmet.append(f"{cond['metric']} unavailable")
                continue
            if not OPS[cond["operator"]](float(value), cond["value"]):
                unmet.append(f"{cond['metric']} {value} 不满足条件")
        if unmet:
            continue
        if int(target.get("impressions") or 0) < int(guards.get("min_impressions") or 0):
            skip(f"展示量 {target.get('impressions')} < 门槛 {guards.get('min_impressions')}")
            continue
        if float(target.get("conversions") or 0) < float(guards.get("min_conversions") or 0):
            skip("转化数低于最小转化门槛（转化可能尚未回传）")
            continue
        if float(guards.get("min_frequency") or 0) > 0 and \
                float(target.get("frequency") or 0) < float(guards["min_frequency"]):
            skip(f"频次 {target.get('frequency')} 低于门槛 {guards['min_frequency']}")
            continue
        created = _parse_dt(target.get("entity_created_at"))
        required_age = max(int(guards.get("min_age_min") or 0), int(guards.get("grace_min") or 0))
        if required_age > 0:
            if created is None:
                skip("缺少对象创建时间，无法校验最小年龄/回传宽限门槛")
                continue
            age_min = (now - created).total_seconds() / 60
            if age_min < required_age:
                skip(f"对象仅创建 {int(age_min)} 分钟，未满门槛 {required_age} 分钟")
                continue
        cooldown = int(guards.get("cooldown_min") or 0)
        if cooldown > 0:
            last_dt = _parse_dt(store.last_target_action_at(rule["id"], target["entity_id"]))
            if last_dt and (now - last_dt) < timedelta(minutes=cooldown):
                skip(f"冷却中（{cooldown} 分钟内已处理过该对象）")
                continue
        if max_actions > 0 and actions_today >= max_actions:
            skip(f"今日动作数已达上限 {max_actions}")
            continue

        before: dict[str, Any] = {}
        after: dict[str, Any] = {}
        note = ""
        atype = effective_action
        result = ""
        if rule_dry:
            result = "proposed"
        elif atype == "notify":
            result = "notified"
            note = ("排期外已强制改为仅通知：未做任何修改。" if forced_notify else "仅通知：满足全部条件，未做任何修改。")
            proposal = notification_proposal(
                action, target_name=target["entity_name"], metric=primary,
                metric_value=target.get(primary), now=now,
                last_sent=store.last_target_action_at(rule["id"], target["entity_id"]))
            before = {"notification": proposal}
            note += " " + proposal["note"]
            if issues:
                note += " " + "; ".join(issues)
        else:
            try:
                if atype == "pause":
                    before, after = {"status": "ACTIVE"}, {"status": "PAUSED"}
                    client.update_status(target["entity_id"], "PAUSED")
                elif atype == "enable":
                    before, after = {"status": "PAUSED"}, {"status": "ACTIVE"}
                    client.update_status(target["entity_id"], "ACTIVE")
                elif atype == "update_budget":
                    budget = int(action["value"])
                    before, after = {}, {"daily_budget": budget}
                    client.update_budget(target["entity_id"], budget)
                else:  # scale_budget
                    current = float(target.get("daily_budget") or 0)
                    if current <= 0:
                        result = "failed"
                        note = "本地报表缺少 daily_budget，无法按比例扩量；请用含预算的同步数据"
                    else:
                        new_budget = int(round(current * (1 + float(action["value"]) / 100)))
                        if cap > 0:
                            new_budget = min(new_budget, cap)
                        if new_budget <= current:
                            result = "skipped"
                            note = "预算上限已到，未调整"
                        else:
                            before, after = {"daily_budget": int(current)}, {"daily_budget": new_budget}
                            client.update_budget(target["entity_id"], new_budget)
                if not result:
                    result = "executed" if live else "simulated"
            except Exception as exc:  # noqa: BLE001 - record failure, keep evaluating
                result = "failed"
                note = str(exc)

        run_id = store.add_rule_run(
            rule_id=rule["id"], target_level=target.get("level", "campaign"),
            target_id=target["entity_id"], target_name=target["entity_name"],
            metric=primary, metric_value=target.get(primary),
            action=atype, result=result, dry_run=rule_dry, before=before, after=after, note=note)
        if result not in ("failed", "skipped"):
            actions_today += 1
        runs.append({"id": run_id, "rule_id": rule["id"], "target_id": target["entity_id"],
                     "target_name": target["entity_name"], "metric": primary,
                     "metric_value": target.get(primary), "action": atype,
                     "result": result, "dry_run": rule_dry, "note": note})
    if runs or issues:
        store.audit("rule_evaluate", "rule", rule["id"],
                    {"matched": len(runs), "acted": len(runs), "skipped": len(skipped),
                     "issues": issues, "live": live, "dry_run": rule_dry})
    return {
        "rule_id": rule["id"], "rule_name": rule.get("name", ""), "runs": runs, "skipped": skipped,
        "issues": issues, "dry_run": rule_dry,
        "condition": cfg["condition"], "conditions": cfg["conditions"], "window": cfg["window"],
        "schedule": sched,
        "action": {"type": effective_action, "value": action.get("value")},
        "summary": {"evaluated": len(targets), "matched": len(runs), "acted": len(runs),
                    "skipped": len(skipped), "unresolved": len(issues)},
    }


def evaluate_all(store: LocalStore, settings: Settings, *, live: bool = False,
                 now: datetime | None = None) -> list[dict[str, Any]]:
    results = []
    for rule in store.list_rules():
        if not rule.get("enabled"):
            rule_cfg = rule.get("config") or {}
            results.append({"rule_id": rule["id"], "rule_name": rule.get("name", ""),
                            "disabled": True, "runs": [], "skipped": [], "issues": [],
                            "dry_run": bool(rule_cfg.get("dry_run", True)),
                            "condition": rule_cfg.get("condition"),
                            "action": rule_cfg.get("action"),
                            "summary": {"evaluated": 0, "matched": 0, "acted": 0, "skipped": 0}})
            continue
        results.append(evaluate_rule(store, rule, settings, live=live, now=now))
    return results


def rollback_run(store: LocalStore, settings: Settings, run_id: int, *, live: bool = False) -> dict[str, Any]:
    run = store.get_rule_run(run_id)
    if not run:
        raise ValueError("执行记录不存在")
    action = run["action"]
    if run["result"] not in ("executed", "simulated"):
        raise ValueError("只有已执行/已模拟的动作才能回滚")
    if action.startswith("rollback"):
        raise ValueError("不能再次回滚回滚动作")
    target_id = run["target_id"]
    if live:
        require_live_credentials(settings)
    client = make_client(settings, live=live)
    before = dict(run.get("after_json") or {})
    if action == "pause":
        client.update_status(target_id, "ACTIVE")
        after = {"status": "ACTIVE"}
    elif action == "enable":
        client.update_status(target_id, "PAUSED")
        after = {"status": "PAUSED"}
    elif action in ("update_budget", "scale_budget"):
        prior = (run.get("before_json") or {}).get("daily_budget")
        if not prior:
            raise ValueError("该记录没有可恢复的原始预算，请到 Meta 后台手工调整")
        client.update_budget(target_id, int(prior))
        after = {"daily_budget": int(prior)}
    else:
        raise ValueError(f"不支持回滚动作：{action}")
    result = "executed" if live else "simulated"
    new_id = store.add_rule_run(
        rule_id=run["rule_id"], target_level=run.get("target_level", ""), target_id=target_id,
        target_name=run.get("target_name", ""), metric=run.get("metric", ""),
        metric_value=run.get("metric_value"), action=f"rollback_{action}", result=result,
        dry_run=run.get("dry_run", True), before=before, after=after,
        note=f"回滚执行记录 #{run_id}")
    store.audit("rule_rollback", "rule_run", run_id, {"new_run": new_id, "live": live})
    return {"id": new_id, "rule_id": run["rule_id"], "target_id": target_id,
            "action": f"rollback_{action}", "result": result, "before": before, "after": after}
