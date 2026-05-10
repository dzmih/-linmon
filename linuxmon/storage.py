from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Generator

from .collector import SystemMetrics


class MetricsStorage:
    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS metrics (
                    id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT    NOT NULL,
                    data      TEXT    NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics(timestamp);

                CREATE TABLE IF NOT EXISTS alerts (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp  TEXT NOT NULL,
                    alert_type TEXT NOT NULL,
                    message    TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(timestamp);
            """)

    def insert_metrics(self, metrics: SystemMetrics) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO metrics (timestamp, data) VALUES (?, ?)",
                (metrics.timestamp.isoformat(), json.dumps(self._serialize(metrics))),
            )

    def insert_alert(self, alert_type: str, message: str) -> None:
        ts = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO alerts (timestamp, alert_type, message) VALUES (?, ?, ?)",
                (ts, alert_type, message),
            )

    def cleanup_old_data(self, retention_days: int = 7) -> None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
        with self._connect() as conn:
            conn.execute("DELETE FROM metrics WHERE timestamp < ?", (cutoff,))
            conn.execute("DELETE FROM alerts WHERE timestamp < ?", (cutoff,))

    def get_recent_metrics(self, hours: int = 24) -> list[dict]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT timestamp, data FROM metrics"
                " WHERE timestamp > ? ORDER BY timestamp DESC",
                (cutoff,),
            ).fetchall()
        return [{"timestamp": r["timestamp"], **json.loads(r["data"])} for r in rows]

    def get_recent_alerts(self, hours: int = 24) -> list[dict]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT timestamp, alert_type, message FROM alerts"
                " WHERE timestamp > ? ORDER BY timestamp DESC",
                (cutoff,),
            ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _serialize(m: SystemMetrics) -> dict:
        return {
            "cpu": {
                "percent": m.cpu.percent,
                "per_core": m.cpu.per_core,
                "freq_mhz": m.cpu.freq_mhz,
                "temp_celsius": m.cpu.temp_celsius,
                "load_avg_1m": m.cpu.load_avg_1m,
                "load_avg_5m": m.cpu.load_avg_5m,
                "load_avg_15m": m.cpu.load_avg_15m,
            },
            "memory": {
                "total_gb": m.memory.total_gb,
                "used_gb": m.memory.used_gb,
                "available_gb": m.memory.available_gb,
                "percent": m.memory.percent,
            },
            "swap": {
                "total_gb": m.swap.total_gb,
                "used_gb": m.swap.used_gb,
                "percent": m.swap.percent,
            },
            "disks": [
                {
                    "path": d.path,
                    "total_gb": d.total_gb,
                    "used_gb": d.used_gb,
                    "free_gb": d.free_gb,
                    "percent": d.percent,
                    "read_mb_s": d.read_mb_s,
                    "write_mb_s": d.write_mb_s,
                }
                for d in m.disks
            ],
            "networks": [
                {
                    "interface": n.interface,
                    "bytes_sent": n.bytes_sent,
                    "bytes_recv": n.bytes_recv,
                    "packets_sent": n.packets_sent,
                    "packets_recv": n.packets_recv,
                    "errors_in": n.errors_in,
                    "errors_out": n.errors_out,
                }
                for n in m.networks
            ],
            "top_processes": [
                {
                    "pid": p.pid,
                    "name": p.name,
                    "cpu_percent": p.cpu_percent,
                    "mem_percent": p.mem_percent,
                    "status": p.status,
                }
                for p in m.top_processes
            ],
        }
