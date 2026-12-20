"""Local configuration loading.

There is deliberately no login screen: credentials come from a local config
file or environment variables that only the operator controls.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass
class Settings:
    access_token: str = ""
    app_id: str = ""
    app_secret: str = ""
    api_backend: str = "rest"
    account_id: str = ""
    page_id: str = ""
    api_version: str = "v24.0"
    task_concurrency: int = 2
    sub_task_concurrency: int = 3
    timeout: int = 60
    max_attempts: int = 3
    retry_base_delay: float = 0.5
    ledger_dir: str = "runs"
    extra: dict = field(default_factory=dict)

    @property
    def base_url(self) -> str:
        return f"https://graph.facebook.com/{self.api_version}"

    def redacted(self) -> dict:
        data = {
            "access_token": "***" if self.access_token else "(unset)",
            "app_id": self.app_id or "(unset)",
            "app_secret": "***" if self.app_secret else "(unset)",
            "api_backend": self.api_backend or "rest",
            "account_id": self.account_id or "(unset)",
            "page_id": self.page_id or "(unset)",
            "api_version": self.api_version,
            "task_concurrency": self.task_concurrency,
            "sub_task_concurrency": self.sub_task_concurrency,
            "timeout": self.timeout,
            "max_attempts": self.max_attempts,
            "retry_base_delay": self.retry_base_delay,
            "ledger_dir": self.ledger_dir,
        }
        data.update(self.extra)
        return data


PLACEHOLDER_TOKENS = {"", "REPLACE_ME", "YOUR_ACCESS_TOKEN", "<your token>"}


def load_settings(path: str | Path | None = None) -> Settings:
    """Merge file config with environment overrides (environment wins)."""
    raw: dict = {}
    if path:
        p = Path(path)
        if not p.is_file():
            raise ConfigError(f"config file not found: {p}")
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid JSON in {p}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ConfigError(f"config root must be an object: {p}")

    known = {f.name for f in Settings.__dataclass_fields__.values()}
    settings = Settings(**{k: v for k, v in raw.items() if k in known})
    settings.extra = {k: v for k, v in raw.items() if k not in known and k != "extra"}

    env_map = {
        "FB_ACCESS_TOKEN": "access_token",
        "FB_APP_ID": "app_id",
        "FB_APP_SECRET": "app_secret",
        "FB_API_BACKEND": "api_backend",
        "FB_AD_ACCOUNT_ID": "account_id",
        "FB_PAGE_ID": "page_id",
        "FB_API_VERSION": "api_version",
    }
    for env_key, attr in env_map.items():
        value = os.environ.get(env_key)
        if value:
            setattr(settings, attr, value)

    settings.api_version = settings.api_version.lstrip("/")
    settings.account_id = _normalize_account_id(settings.account_id)
    return settings


def _normalize_account_id(value: str) -> str:
    value = (value or "").strip()
    if value and not value.startswith("act_"):
        return f"act_{value}"
    return value


def require_live_credentials(settings: Settings) -> None:
    if settings.access_token in PLACEHOLDER_TOKENS:
        raise ConfigError(
            "no usable access token; set FB_ACCESS_TOKEN or 'access_token' in the local config"
        )
    if not settings.account_id:
        raise ConfigError("account_id is required for live runs")
