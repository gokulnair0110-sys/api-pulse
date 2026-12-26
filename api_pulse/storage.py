"""SQLite history store for API Pulse check runs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from api_pulse.checker import CheckResult

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS check_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    status TEXT NOT NULL,
    http_status INTEGER,
    latency_ms REAL NOT NULL,
    attempts INTEGER NOT NULL,
    missing_keys_json TEXT NOT NULL,
    error TEXT,
    checked_at TEXT NOT NULL
);
"""


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn


def save_results(db_path: Path, results: list[CheckResult]) -> None:
    """Persist a batch of check results using parameterized SQL."""
    with closing(_connect(db_path)) as conn:
        conn.execute(SCHEMA_SQL)
        conn.executemany(
            """
            INSERT INTO check_runs (
                name, url, status, http_status, latency_ms,
                attempts, missing_keys_json, error, checked_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r.name,
                    r.url,
                    r.status,
                    r.http_status,
                    r.latency_ms,
                    r.attempts,
                    json.dumps(list(r.missing_keys)),
                    r.error,
                    r.checked_at,
                )
                for r in results
            ],
        )
        conn.commit()


def fetch_summary(db_path: Path) -> list[dict[str, Any]]:
    """Aggregate uptime percentage and average latency per endpoint."""
    if not db_path.exists():
        return []
    with closing(_connect(db_path)) as conn:
        conn.execute(SCHEMA_SQL)
        rows = conn.execute(
            """
            SELECT
                name,
                COUNT(*) AS total_runs,
                SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) AS ok_runs,
                ROUND(AVG(latency_ms), 1) AS avg_latency_ms,
                MAX(checked_at) AS last_checked_at
            FROM check_runs
            GROUP BY name
            ORDER BY name ASC
            """
        ).fetchall()

    return [
        {
            "name": row["name"],
            "total_runs": row["total_runs"],
            "uptime_pct": round((row["ok_runs"] / row["total_runs"]) * 100, 1) if row["total_runs"] else 0.0,
            "avg_latency_ms": row["avg_latency_ms"],
            "last_checked_at": row["last_checked_at"],
        }
        for row in rows
    ]
