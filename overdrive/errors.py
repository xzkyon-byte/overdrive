"""Classify Graph API / network failures into stable classes with Chinese advice.

Reference: Meta Graph API error codes are public; unknown codes fall back to
UNKNOWN and are never treated as validation errors.
"""
from __future__ import annotations

from dataclasses import dataclass

AUTH = "AUTH"
PERMISSION = "PERMISSION"
RATE_LIMIT = "RATE_LIMIT"
VALIDATION = "VALIDATION"
POLICY_REJECTED = "POLICY_REJECTED"
NOT_FOUND = "NOT_FOUND"
NETWORK = "NETWORK"
UNKNOWN = "UNKNOWN"

# code -> (class, title, advice, retryable)
CODE_MAP: dict[int, tuple[str, str, str, bool]] = {
    190: (AUTH, "登录授权已失效", "请到「账户」中重新授权 Facebook 账户，或重新粘贴长期访问令牌", False),
    102: (AUTH, "会话已过期", "请重新授权 Facebook 账户", False),
    10: (PERMISSION, "缺少接口权限", "请确认授权时勾选了 ads_management、ads_read、pages_show_list 等权限并重新授权", False),
    200: (PERMISSION, "缺少接口权限", "当前令牌没有执行该操作的权限，请检查应用权限与账户角色", False),
    294: (PERMISSION, "应用未获授权", "需要先在 Meta 开发者后台完成应用审核或为测试账户授予权限", False),
    17: (RATE_LIMIT, "接口调用频率超限", "已触发限流，稍后自动重试；可降低并发或减少账户数量", True),
    613: (RATE_LIMIT, "接口调用频率超限", "已触发限流，稍后自动重试；可降低并发或减少账户数量", True),
    4: (RATE_LIMIT, "应用级限流", "降低并发后稍后重试", True),
    32: (RATE_LIMIT, "页面级限流", "稍后重试", True),
    80004: (RATE_LIMIT, "广告管理接口限流", "降低单账户并发并稍后重试", True),
    80001: (RATE_LIMIT, "广告管理接口限流", "降低单账户并发并稍后重试", True),
    2446079: (RATE_LIMIT, "广告管理接口限流", "降低单账户并发并稍后重试", True),
    100: (VALIDATION, "参数校验失败", "请检查报错字段的名称、取值与格式；修正后重新提交该任务", False),
    368: (POLICY_REJECTED, "账户因政策问题被临时限制", "请到 Meta 后台查看账户状态并完成整改/申诉；不要重复提交", False),
    1487: (POLICY_REJECTED, "广告内容未通过审核", "请根据审核原因修改素材或文案后重新提交", False),
    803: (NOT_FOUND, "对象不存在", "检查账户/系列/广告组 ID 是否属于该广告账户", False),
    1: (UNKNOWN, "Meta 服务暂时异常", "可稍后重试", True),
    2: (UNKNOWN, "Meta 服务暂时异常", "可稍后重试", True),
}


@dataclass
class ClassifiedError:
    error_class: str
    title: str
    advice: str
    retryable: bool

    def format(self, detail: str) -> str:
        detail = (detail or "").strip()
        head = f"[{self.error_class}] {self.title}"
        if detail:
            head += f"：{detail}"
        if self.advice:
            head += f"（建议：{self.advice}）"
        return head


def classify(code: int | None, message: str = "", subcode: int | None = None) -> ClassifiedError:
    if code in CODE_MAP:
        cls, title, advice, retry = CODE_MAP[code]  # type: ignore[index]
        if code == 190 and subcode == 463:
            title = "访问令牌已过期"
            advice = "请重新授权 Facebook 账户以获取新令牌"
        return ClassifiedError(cls, title, advice, retry)

    lowered = (message or "").lower()
    if any(k in lowered for k in ("rate limit", "too many calls", "request limit", "throttle")):
        return ClassifiedError(RATE_LIMIT, "接口调用频率超限", "稍后重试，并降低并发", True)
    if any(k in lowered for k in ("expired", "invalid oauth", "access token")):
        return ClassifiedError(AUTH, "登录授权已失效", "请重新授权 Facebook 账户", False)
    if any(k in lowered for k in ("permission", "not authorized", "access denied")):
        return ClassifiedError(PERMISSION, "缺少接口权限", "请检查应用权限与账户角色", False)
    if any(k in lowered for k in ("not approved", "policy", "violat", "rejected", "disapprov")):
        return ClassifiedError(POLICY_REJECTED, "广告内容未通过审核", "请根据审核原因修改素材或文案后重新提交", False)
    if any(k in lowered for k in ("does not exist", "not found", "unknown object")):
        return ClassifiedError(NOT_FOUND, "对象不存在", "检查对象 ID 是否属于该广告账户", False)
    if any(k in lowered for k in ("invalid parameter", "must be", "required", "unsupported")):
        return ClassifiedError(VALIDATION, "参数校验失败", "请检查报错字段后重新提交", False)
    return ClassifiedError(UNKNOWN, "未知错误", "保留原始错误信息以便排查", False)
