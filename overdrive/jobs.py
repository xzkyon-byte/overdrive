"""Job registry for the local console, backed by an optional SQLite store.

Runs plans on a background thread and exposes live status: waiting /
publishing / success / failed / cancelled, progress, success / failed /
skipped / total counters, timestamps and error remark. When a JobStore is
supplied snapshots survive restarts; interrupted jobs are marked failed with
an explanatory remark. Supports cancel and re-submit from the stored document.
"""
from __future__ import annotations

import threading
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

from .client import make_client
from .config import Settings
from .queue import Ledger, TaskRunner, build_plan
from .storage import JobStore

ROOT = Path(__file__).resolve().parent.parent

STATUS_WAITING = "waiting"
STATUS_PUBLISHING = "publishing"
STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

INTERRUPTED_REMARK = "服务在任务执行期间重启，任务已中断；请重新提交任务"


def _fmt(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else datetime.now().timestamp()).strftime(
        "%Y-%m-%d %H:%M:%S"
    )


class JobManager:
    def __init__(self, store: JobStore | None = None, app_store=None) -> None:
        self._lock = threading.RLock()
        self._store = store
        self.app_store = app_store
        self._jobs: list[dict[str, Any]] = []
        self._seq = 0
        if store is not None:
            loaded = store.load_all()
            loaded.sort(key=lambda j: int(j.get("id") or 0), reverse=True)
            for job in loaded:
                if job.get("status") in (STATUS_WAITING, STATUS_PUBLISHING):
                    job["status"] = STATUS_FAILED
                    job["finished_at"] = _fmt()
                    prev = job.get("remark") or ""
                    job["remark"] = f"{prev}；{INTERRUPTED_REMARK}" if prev else INTERRUPTED_REMARK
                    store.save(job)
                self._jobs.append(job)
            self._seq = max((int(j.get("id") or 0) for j in loaded), default=0)

    # ---- persistence helper ----------------------------------------
    def _save(self, job: dict[str, Any]) -> None:
        if self._store is not None:
            try:
                self._store.save(job)
            except Exception:
                pass

    # ---- queries ---------------------------------------------------
    def list(self, *, brief: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            jobs = list(self._jobs)
        keys = ["id", "name", "mode", "status", "progress", "total", "success", "failed",
                "skipped", "created_at", "finished_at", "remark", "ledger",
                "tenant_id", "platforms", "live"]
        out = []
        for job in jobs:
            if brief:
                out.append({k: job.get(k) for k in keys})
            else:
                out.append(self._snapshot(job))
        return out

    def get(self, job_id: int) -> dict[str, Any] | None:
        with self._lock:
            for job in self._jobs:
                if job["id"] == job_id:
                    return self._snapshot(job)
        return None

    def clear(self, tenant_id: int | None = None) -> int:
        with self._lock:
            def mine(j: dict[str, Any]) -> bool:
                return tenant_id is None or int(j.get("tenant_id") or 0) == int(tenant_id)

            kept = [j for j in self._jobs
                    if j["status"] == STATUS_PUBLISHING or not mine(j)]
            removed = [j for j in self._jobs
                       if j["status"] != STATUS_PUBLISHING and mine(j)]
            self._jobs = kept
        if self._store is not None and removed:
            try:
                self._store.delete([j["id"] for j in removed])
            except Exception:
                pass
        return len(removed)

    def _snapshot(self, job: dict[str, Any]) -> dict[str, Any]:
        return {**job, "results": list(job.get("results") or []),
                "steps": list(job.get("steps") or [])}

    def _notify_finished(self, job: dict[str, Any]) -> None:
        """Best-effort in-app notification when a job reaches a terminal status."""
        add = getattr(self.app_store, "add_notification", None)
        if not callable(add):
            return
        status = job.get("status")
        name = str(job.get("name") or f"任务 #{job.get('id')}")
        if status == STATUS_SUCCESS:
            title = f"任务完成：{name}"
        elif status == STATUS_CANCELLED:
            title = f"任务已取消：{name}"
        else:
            title = f"任务失败：{name}"
        body = (f"成功 {job.get('success', 0)} · 失败 {job.get('failed', 0)} · "
                f"共 {job.get('total', 0)}（{'live' if job.get('live') else '干跑'}）")
        remark = str(job.get("remark") or "").strip()
        if remark:
            body += f"；{remark[:140]}"
        try:
            add(tenant_id=int(job.get("tenant_id") or 0), kind="job", title=title,
                body=body, link="#jobs")
        except Exception:  # noqa: BLE001 – a notification must never break a job
            pass

    # ---- cancel / retry --------------------------------------------
    def cancel(self, job_id: int) -> dict[str, Any]:
        with self._lock:
            job = next((j for j in self._jobs if j["id"] == job_id), None)
            if not job:
                raise ValueError("任务不存在")
            if job["status"] in (STATUS_SUCCESS, STATUS_FAILED, STATUS_CANCELLED):
                raise ValueError("任务已结束，无需取消")
            job["cancel_requested"] = True
            if job["status"] == STATUS_WAITING:
                job["status"] = STATUS_CANCELLED
                job["finished_at"] = _fmt()
                job["remark"] = "任务已取消（尚未开始执行）"
                self._save(job)
                self._notify_finished(job)
                return self._snapshot(job)
            self._save(job)
            return self._snapshot(job)

    def retry(self, job_id: int, settings: Settings) -> dict[str, Any]:
        with self._lock:
            job = next((j for j in self._jobs if j["id"] == job_id), None)
            if not job:
                raise ValueError("任务不存在")
            document = job.get("document")
            live = bool(job.get("live"))
        if not document:
            raise ValueError("该任务没有保存原始配置，无法再次提交")
        return self.start(settings, document, live=live, tenant_id=int(job.get("tenant_id") or 0))

    # ---- start -----------------------------------------------------
    def start(self, settings: Settings, document: dict, *, live: bool = False,
              tenant_id: int = 0) -> dict[str, Any]:
        plans = build_plan(settings, document)
        total = sum(len(p.units) for p in plans)
        names = [p.name for p in plans]
        platforms: list[str] = []
        for task in (document or {}).get("tasks") or []:
            if isinstance(task, dict):
                plat = str(task.get("platform") or "facebook")
                if plat not in platforms:
                    platforms.append(plat)
        with self._lock:
            self._seq += 1
            job = {
                "id": self._seq,
                "name": names[0] if len(names) == 1 else f"{names[0]} 等 {len(names)} 个系列",
                "task_names": names,
                "mode": "live" if live else "dry-run",
                "status": STATUS_WAITING,
                "progress": 0,
                "total": total,
                "success": 0,
                "failed": 0,
                "skipped": 0,
                "created_at": _fmt(),
                "started_at": None,
                "finished_at": None,
                "remark": "",
                "ledger": None,
                "live": live,
                "platforms": platforms,
                "tenant_id": int(tenant_id or 0),
                "cancel_requested": False,
                "document": document,
                "results": [],
                "steps": [],
            }
            self._jobs.insert(0, job)
            self._save(job)
        worker = threading.Thread(target=self._run, args=(job["id"], settings, plans, live),
                                  name=f"job-{job['id']}", daemon=True)
        worker.start()
        return self.get(job["id"]) or {}

    # ---- worker ----------------------------------------------------
    def _run(self, job_id: int, settings: Settings, plans, live: bool) -> None:
        errors: list[str] = []

        def find() -> dict[str, Any] | None:
            with self._lock:
                return next((j for j in self._jobs if j["id"] == job_id), None)

        job = find()
        if not job or job.get("status") == STATUS_CANCELLED:
            return

        def on_event(event: dict[str, Any]) -> None:
            target = find()
            if not target:
                return
            etype = event.get("type")
            with self._lock:
                if etype == "unit_success":
                    target["success"] += 1
                elif etype == "unit_failed":
                    target["failed"] += 1
                    msg = event.get("error") or "未知错误"
                    errors.append(str(msg))
                    if len(errors) <= 5:
                        target["remark"] = "；".join(errors[:5])
                elif etype == "unit_skipped":
                    target["skipped"] = int(target.get("skipped") or 0) + 1
                total = max(1, target["total"])
                done = target["success"] + target["failed"] + int(target.get("skipped") or 0)
                target["progress"] = min(100, int(round(done / total * 100)))
                self._save(target)

        with self._lock:
            if job.get("cancel_requested"):
                job["status"] = STATUS_CANCELLED
                job["finished_at"] = _fmt()
                job["remark"] = "任务已取消"
                self._save(job)
                self._notify_finished(job)
                return
            job["status"] = STATUS_PUBLISHING
            job["started_at"] = _fmt()
            self._save(job)

        try:
            ledger = Ledger(str(ROOT / settings.ledger_dir))
            client = make_client(settings, live=live)
            runner = TaskRunner(
                settings, client, ledger, on_event=on_event, store=self.app_store,
                should_cancel=lambda: bool((find() or {}).get("cancel_requested")),
            )
            results = runner.run(plans)
            with self._lock:
                target = find()
                if target:
                    target["ledger"] = ledger.path.name if ledger.path else None
                    target["results"] = results
                    target["steps"] = runner.records
                    if target.get("cancel_requested"):
                        target["status"] = STATUS_CANCELLED
                        prev = target.get("remark") or ""
                        target["remark"] = f"{prev}；任务已取消" if prev else "任务已取消"
                    elif target["failed"] == 0 and not any(r.get("error") for r in results):
                        target["status"] = STATUS_SUCCESS
                        target["progress"] = 100
                        target["remark"] = target["remark"] or ""
                    else:
                        target["status"] = STATUS_FAILED
                        if not target["remark"]:
                            errs = [r.get("error") for r in results if r.get("error")]
                            target["remark"] = "；".join(str(e) for e in errs[:5]) or "存在失败步骤"
                    target["finished_at"] = _fmt()
                    self._save(target)
                    self._notify_finished(target)
        except Exception as exc:  # noqa: BLE001 - report honest failure state
            with self._lock:
                target = find()
                if target:
                    target["status"] = STATUS_FAILED
                    target["finished_at"] = _fmt()
                    target["remark"] = f"{exc}"
                    target["steps"].append({
                        "at": _fmt(), "step": "job_error", "status": "failed",
                        "error": str(exc), "trace": traceback.format_exc(limit=3),
                    })
                    self._save(target)
                    self._notify_finished(target)
