"""Creative concept de-duplication advisory (offline, read-only).

Meta's Andromeda retrieval + GEM ranking treat near-identical creatives as one
concept: they share learning and compete for delivery. This module flags such
variants BEFORE upload. It never blocks a create and never calls Meta.
"""
from __future__ import annotations

import re
from itertools import combinations
from typing import Any

from .appstore import LocalStore

STOP = {"ugc", "video", "image", "ad", "广告", "素材", "the", "a", "an", "of", "and"}
META_NOTE = (
    "Meta 会把人设/场景/角度/形式相近的素材归为同一创意，共享学习并互相抢量。"
    "换配色、换 CTA、换裁剪通常不算新概念；建议人设、场景、动机、证明方式至少改变两项。"
)


def _tokens(text: str) -> set[str]:
    parts = re.split(r"[^0-9A-Za-z\u4e00-\u9fff]+", str(text or "").lower())
    return {p for p in parts if len(p) > 1 and p not in STOP}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def normalize_item(raw: dict | None) -> dict[str, Any]:
    raw = raw or {}
    item = {
        "id": str(raw.get("id") or raw.get("name") or ""),
        "name": str(raw.get("name") or ""),
        "concept": str(raw.get("concept") or ""),
        "hook": str(raw.get("hook") or ""),
        "visual": str(raw.get("visual") or raw.get("visual_style") or ""),
        "format": str(raw.get("format") or ""),
        "tags": raw.get("tags") if isinstance(raw.get("tags"), list) else
                [t.strip() for t in re.split(r"[,，/|]", str(raw.get("tags") or "")) if t.strip()],
        "language": str(raw.get("language") or ""),
    }
    item["tokens"] = _tokens(" ".join([
        item["name"], item["concept"], item["hook"], item["visual"],
        item["format"], " ".join(item["tags"]),
    ]))
    return item


def items_from_assets(store: LocalStore, tenant_id: int | None = None) -> list[dict]:
    """Build comparison items from the local asset library tags/filenames."""
    out = []
    for row in store.list_assets(tenant_id=tenant_id):
        out.append(normalize_item({
            "id": row.get("id"), "name": row.get("filename") or "",
            "tags": row.get("tags") or "", "language": row.get("language") or "",
            "format": row.get("kind") or "",
        }))
    return out


def _shared(a: dict, b: dict) -> list[str]:
    shared = []
    for key, label in (("concept", "概念"), ("hook", "钩子"), ("visual", "视觉风格"),
                       ("format", "形式")):
        if a[key] and a[key] == b[key]:
            shared.append(f"{label}相同（{a[key]}）")
    common = _jaccard(set(a["tags"]), set(b["tags"]))
    if common >= 0.5:
        shared.append("标签高度重合")
    return shared


def check(items: list[dict], *, threshold: float = 0.55) -> dict[str, Any]:
    """Group near-duplicate concepts using a conservative similarity threshold."""
    normalized = [normalize_item(i) for i in (items or [])]
    if len(normalized) < 2:
        return {
            "items": normalized, "groups": [], "checked": len(normalized),
            "duplicate_items": 0, "threshold": threshold,
            "basis": META_NOTE, "auto_action": "none",
        }

    parent = list(range(len(normalized)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: int, y: int) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[max(rx, ry)] = min(rx, ry)

    pairs = []
    for i, j in combinations(range(len(normalized)), 2):
        a, b = normalized[i], normalized[j]
        score = round(_jaccard(a["tokens"], b["tokens"]), 3)
        shared = _shared(a, b)
        same_core = bool(a["concept"] and a["concept"] == b["concept"] and
                         a["hook"] and a["hook"] == b["hook"])
        similar = same_core or score >= threshold or len(shared) >= 2
        if similar:
            union(i, j)
            pairs.append({"a": a["id"], "b": b["id"], "score": score, "shared": shared})

    buckets: dict[int, list[int]] = {}
    for idx in range(len(normalized)):
        buckets.setdefault(find(idx), []).append(idx)
    groups = []
    for root, idxs in sorted(buckets.items()):
        if len(idxs) < 2:
            continue
        group_pairs = [p for p in pairs if p["a"] in [normalized[i]["id"] for i in idxs]
                       and p["b"] in [normalized[i]["id"] for i in idxs]]
        groups.append({
            "members": [{k: normalized[i][k] for k in ("id", "name", "concept", "hook", "visual", "format", "tags")}
                        for i in idxs],
            "similarity": max((p["score"] for p in group_pairs), default=0),
            "reasons": sorted({r for p in group_pairs for r in p["shared"]}),
            "risk": "high" if len(idxs) >= 3 or (group_pairs and max(p["score"] for p in group_pairs) >= 0.8)
                    else "medium",
            "recommendation": META_NOTE,
        })

    return {
        "items": [{k: i[k] for k in ("id", "name", "concept", "hook", "visual", "format", "tags")}
                  for i in normalized],
        "groups": groups, "checked": len(normalized),
        "duplicate_items": sum(len(g["members"]) for g in groups),
        "threshold": threshold, "basis": META_NOTE, "auto_action": "none",
    }


# ---- business labels (映射到竞品的素材质量语言) --------------------------
# Our similarity groups are heuristic; these labels are ADVISORY and local.
# They are NOT the server-side boolean flags used by Mobgi's creative cloud.
LABEL_DEFS = {
    "extremely_similar": "极端相似",
    "duplicate": "重复",
    "crowding": "同质化挤压",
    "potential": "潜力",
    "original": "原创",
}


def label_check(result: dict[str, Any]) -> dict[str, Any]:
    """Map check() groups + item signals into filterable business labels.

    Uses only observable local data; anything unknown is left unlabeled rather
    than guessed. Returns an index so the UI can filter assets by label.
    """
    labels: dict[str, list[str]] = {k: [] for k in LABEL_DEFS}
    by_id: dict[str, str] = {}
    for group in result.get("groups") or []:
        risk = group.get("risk")
        score = float(group.get("similarity") or 0)
        reasons = group.get("reasons") or []
        label = "extremely_similar" if (risk == "high" and score >= 0.8) else \
                "crowding" if len(group.get("members") or []) >= 3 else "duplicate"
        for member in group.get("members") or []:
            mid = str(member.get("id") or "")
            if mid:
                labels[label].append(mid)
                by_id[mid] = label
    for item in result.get("items") or []:
        iid = str(item.get("id") or "")
        if iid in by_id:
            continue
        # A lone item with a distinctive concept/hook is "potential"; otherwise
        # leave unlabeled. Never fabricate quality flags from missing data.
        if item.get("concept") and item.get("hook") and iid:
            labels["potential"].append(iid)
            by_id[iid] = "potential"
    return {
        "labels": {k: {"label": LABEL_DEFS[k], "ids": v} for k, v in labels.items()},
        "item_labels": by_id,
        "note": "标签由本地相似性启发式推导，仅供筛选参考；不是服务端质量判定，不含真实消耗/ROI 数据。",
        "auto_action": "none",
    }
