"""SQLite persistence for jobs (stdlib only).

One row per job with a JSON snapshot. Small local data set; WAL mode keeps
writes cheap even while SSE/HTTP threads read.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any


class JobStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS jobs ("
            " id INTEGER PRIMARY KEY,"
            " payload TEXT NOT NULL,"
            " updated_at TEXT NOT NULL)"
        )
        self._conn.commit()

    def save(self, job: dict[str, Any]) -> None:
        payload = json.dumps(job, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                "INSERT INTO jobs (id, payload, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at",
                (job["id"], payload, datetime.now().isoformat(timespec="seconds")),
            )
            self._conn.commit()

    def load_all(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT payload FROM jobs ORDER BY id DESC").fetchall()
        out = []
        for (payload,) in rows:
            try:
                out.append(json.loads(payload))
            except json.JSONDecodeError:
                continue
        return out

    def delete(self, ids: list[int]) -> None:
        if not ids:
            return
        with self._lock:
            self._conn.executemany("DELETE FROM jobs WHERE id = ?", [(i,) for i in ids])
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
