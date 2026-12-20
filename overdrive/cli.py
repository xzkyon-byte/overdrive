"""Command line entry point.

    python -m overdrive doctor  --config config.json
    python -m overdrive preview --config config.json --tasks tasks.json
    python -m overdrive run     --config config.json --tasks tasks.json [--live]
    python -m overdrive me      --config config.json [--live]

Network calls only happen with --live. Everything else is a local preview.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .client import GraphClient, GraphAPIError
from .config import ConfigError, load_settings, require_live_credentials
from .queue import Ledger, TaskRunner, build_plan


def _load_tasks(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"tasks file not found: {p}")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"invalid JSON in {p}: {exc}") from exc


def _client(settings, live: bool) -> GraphClient:
    if live:
        require_live_credentials(settings)
    return GraphClient(settings, live=live)


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", default=argparse.SUPPRESS, help="local config file (or use FB_* env vars)")
    common.add_argument("--live", action="store_true", default=argparse.SUPPRESS,
                        help="actually send API requests (default: dry-run)")

    parser = argparse.ArgumentParser(prog="overdrive", description="OVERDRIVE · 超频投放中枢 — multi-platform ads operations console")
    parser.add_argument("--config", default="config.json", help="local config file (or use FB_* env vars)")
    parser.add_argument("--live", action="store_true", help="actually send API requests (default: dry-run)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", parents=[common], help="inspect local config without any network call")
    preview = sub.add_parser("preview", parents=[common], help="print the full request plan, no network")
    preview.add_argument("--tasks", default="tasks.example.json")
    run = sub.add_parser("run", parents=[common], help="execute the plan (dry-run unless --live)")
    run.add_argument("--tasks", default="tasks.example.json")
    sub.add_parser("me", parents=[common], help="call /me (dry-run unless --live)")
    sub.add_parser("accounts", parents=[common], help="call /me/adaccounts (dry-run unless --live)")
    ui = sub.add_parser("ui", parents=[common], help="start the local visual console")
    ui.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    if args.command == "ui":
        from .webui import serve
        serve(port=args.port)
        return 0

    try:
        config_path = Path(args.config)
        if config_path.is_file():
            settings = load_settings(config_path)
        else:
            if args.command == "run" and args.config == "config.json":
                raise ConfigError(
                    "config.json not found; copy config.example.json to config.json, "
                    "or pass --config <path>, or set FB_* environment variables"
                )
            settings = load_settings(None)
        client = _client(settings, args.live)

        if args.command == "doctor":
            print(json.dumps({
                "python": sys.version.split()[0],
                "config": args.config,
                "settings": settings.redacted(),
                "base_url": settings.base_url,
                "mode": "live" if args.live else "dry-run (no network)",
            }, ensure_ascii=False, indent=2))
            return 0

        if args.command == "me":
            print(json.dumps(client.get_me(), ensure_ascii=False, indent=2))
            return 0
        if args.command == "accounts":
            print(json.dumps(client.list_accounts(), ensure_ascii=False, indent=2))
            return 0

        document = _load_tasks(args.tasks)
        plans = build_plan(settings, document)
        if args.command == "preview":
            print(json.dumps([
                {
                    "task": p.name,
                    "account_id": p.account_id or "(from config)",
                    "campaign": p.campaign,
                    "units": [
                        {"asset": u.asset, "creative": u.creative, "adset": u.adset, "ad": u.ad}
                        for u in p.units
                    ],
                }
                for p in plans
            ], ensure_ascii=False, indent=2))
            print(f"\n{len(plans)} task(s), {sum(len(p.units) for p in plans)} ad unit(s). No requests sent.", file=sys.stderr)
            return 0

        ledger = Ledger(settings.ledger_dir)
        runner = TaskRunner(settings, client, ledger)
        results = runner.run(plans)
        print(json.dumps({
            "mode": "live" if args.live else "dry-run",
            "ledger": str(ledger.path) if ledger.path else None,
            "results": results,
            "failed_steps": [r for r in runner.records if r.get("status") == "failed"],
        }, ensure_ascii=False, indent=2))
        return 0
    except (ConfigError, GraphAPIError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
