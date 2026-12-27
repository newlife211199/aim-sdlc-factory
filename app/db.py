"""SQLite WAL database layer for Mini Video Factory."""

from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS batches (
    id TEXT PRIMARY KEY,
    prompt TEXT NOT NULL,
    render_mode TEXT NOT NULL,
    palette TEXT NOT NULL,
    voice TEXT NOT NULL,
    ai_provider TEXT NOT NULL,
    max_videos INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    render_mode TEXT NOT NULL,
    palette TEXT NOT NULL,
    voice TEXT NOT NULL,
    ai_provider TEXT NOT NULL,
    voice_status TEXT,
    duration_s REAL,
    qc_passed INTEGER,
    reviewer TEXT,
    review_note TEXT,
    error_message TEXT,
    brief_json TEXT NOT NULL,
    script_json TEXT,
    scenes_json TEXT,
    qc_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    scripted_at TEXT,
    scenes_at TEXT,
    voiced_at TEXT,
    rendered_at TEXT,
    qc_at TEXT,
    reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    from_step TEXT NOT NULL,
    status TEXT NOT NULL,
    current_step TEXT,
    completed_steps_json TEXT NOT NULL,
    step_progress_json TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 1,
    error_message TEXT,
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    actor TEXT NOT NULL,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

_VALID_TABLES = frozenset({"batches", "projects", "jobs"})


class Database:
    """Thread-safe SQLite WAL helper using stdlib sqlite3."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def init_schema(self) -> None:
        with self._lock:
            conn = self.connect()
            try:
                conn.executescript(SCHEMA_SQL)
                conn.commit()
            finally:
                conn.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        with self._lock:
            conn = self.connect()
            try:
                cur = conn.execute(sql, params)
                conn.commit()
                return cur
            finally:
                conn.close()

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        conn = self.connect()
        try:
            return conn.execute(sql, params).fetchone()
        finally:
            conn.close()

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        conn = self.connect()
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def next_id(self, prefix: str, table: str) -> str:
        if table not in _VALID_TABLES:
            raise ValueError(f"Unsupported table for next_id: {table}")
        pattern = re.compile(rf"^{re.escape(prefix)}-(\d+)$")
        rows = self.fetchall(f"SELECT id FROM {table}")
        max_num = 0
        for row in rows:
            match = pattern.match(str(row["id"]))
            if match:
                max_num = max(max_num, int(match.group(1)))
        return f"{prefix}-{max_num + 1:03d}"
