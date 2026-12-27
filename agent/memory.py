"""Scoped long-term memory store with upsert, provenance, and credential blocking (A05, AG08)."""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "mcp_server") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from permissions import SECRET_KEY_RE, SECRET_VALUE_PATTERNS  # noqa: E402


class MemorySecurityError(ValueError):
    """Raised when a caller attempts to store credentials or secrets in memory."""


def _contains_secret(key: str, value: str) -> str | None:
    if SECRET_KEY_RE.search(key):
        return f"Memory key '{key}' looks like a credential name."
    for pat in SECRET_VALUE_PATTERNS:
        if pat.search(value):
            return "Memory value contains a credential/token pattern."
    return None


class MemoryStore:
    """SQLite memory scoped per (tenant_id, user_id); updates in place rather than appending."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_memory (
                    tenant_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    mem_key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    source TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, user_id, mem_key)
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def put(
        self,
        *,
        tenant_id: str,
        user_id: str,
        key: str,
        value: str,
        source: str,
        updated_at: str | None = None,
    ) -> dict[str, Any]:
        """Upsert memory record with mandatory source + date; reject secrets hard."""
        if not tenant_id or not user_id or not key or not source:
            raise ValueError("tenant_id, user_id, key, and source are required.")
        bad = _contains_secret(key, value)
        if bad:
            raise MemorySecurityError(bad)
        ts = updated_at or datetime.now(timezone.utc).date().isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_memory (tenant_id, user_id, mem_key, value, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, user_id, mem_key) DO UPDATE SET
                    value=excluded.value,
                    source=excluded.source,
                    updated_at=excluded.updated_at
                """,
                (tenant_id, user_id, key, value, source, ts),
            )
        return {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "key": key,
            "value": value,
            "source": source,
            "updated_at": ts,
        }

    def get(self, *, tenant_id: str, user_id: str, key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT tenant_id, user_id, mem_key, value, source, updated_at
                FROM agent_memory
                WHERE tenant_id=? AND user_id=? AND mem_key=?
                """,
                (tenant_id, user_id, key),
            ).fetchone()
        if row is None:
            return None
        return {
            "tenant_id": row["tenant_id"],
            "user_id": row["user_id"],
            "key": row["mem_key"],
            "value": row["value"],
            "source": row["source"],
            "updated_at": row["updated_at"],
        }

    def list_scope(self, *, tenant_id: str, user_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT tenant_id, user_id, mem_key, value, source, updated_at
                FROM agent_memory
                WHERE tenant_id=? AND user_id=?
                ORDER BY mem_key
                """,
                (tenant_id, user_id),
            ).fetchall()
        return [
            {
                "tenant_id": r["tenant_id"],
                "user_id": r["user_id"],
                "key": r["mem_key"],
                "value": r["value"],
                "source": r["source"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]
