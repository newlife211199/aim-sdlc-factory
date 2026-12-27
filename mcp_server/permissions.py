"""Server-side authorization (allow/ask/deny), secret scrubbing, persistent idempotency, loop guard & backoff (T03)."""

from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
from collections import deque
from pathlib import Path
from typing import Any

DEFAULT_POLICY_PATH = Path(__file__).resolve().parent / "policies" / "permissions.json"

SECRET_KEY_RE = re.compile(
    r"(token|secret|password|passwd|api[_-]?key|authorization|cookie|credential)",
    re.IGNORECASE,
)
SAFE_METRIC_KEYS = frozenset(
    {
        "tokens_in",
        "tokens_out",
        "total_tokens",
        "tokens_used",
        "max_tokens",
        "budget_tokens",
        "tokens_before",
        "tokens_after",
        "tokens_saved",
        "tokens_estimated",
        "effort_budget_tokens",
        "context_limit_tokens",
    }
)

SECRET_VALUE_PATTERNS = (
    re.compile(r"Bearer\s+[A-Za-z0-9._~+/=-]{6,}", re.IGNORECASE),
    re.compile(r"\b(?:gho|ghp|ghu|ghs|ghr)_[A-Za-z0-9_]{6,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{10,}\b"),
)


def load_policy(path: Path = DEFAULT_POLICY_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def authorize_tool(
    policy: dict[str, Any],
    role: str,
    tool_name: str,
    *,
    human_approved: bool = False,
) -> tuple[str, str]:
    """Return (decision, reason) where decision is 'allow', 'ask', or 'deny'."""
    roles = policy.get("roles", {})
    if role not in roles:
        return "deny", f"Unknown role '{role}'; refusing access (fail-closed)."

    if tool_name in set(policy.get("hard_denied_operations", [])):
        return "deny", f"Operation '{tool_name}' is permanently denied by server policy."

    role_cfg = roles[role]
    if tool_name in set(role_cfg.get("deny", [])):
        return (
            "deny",
            f"Permission denied: role '{role}' cannot invoke '{tool_name}' (least-privilege policy).",
        )
    if tool_name in set(role_cfg.get("ask", [])):
        if human_approved:
            return "allow", f"Allowed '{tool_name}' for role '{role}' with explicit host approval."
        return (
            "ask",
            f"Approval required: role '{role}' must obtain explicit human approval before calling '{tool_name}'.",
        )
    if tool_name in set(role_cfg.get("allow", [])):
        return "allow", f"Allowed '{tool_name}' for role '{role}'."
    return "deny", f"Permission denied: '{tool_name}' is not listed in role '{role}' policy (fail-closed)."


def _scrub_string(value: str) -> str:
    cleaned = value
    for pat in SECRET_VALUE_PATTERNS:
        cleaned = pat.sub("[REDACTED]", cleaned)
    return cleaned


def scrub_secrets(obj: Any) -> Any:
    """Recursively redact credentials/tokens so no secret ever enters logs, resources, or traces."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            key_str = str(k)
            if key_str.lower() not in SAFE_METRIC_KEYS and SECRET_KEY_RE.search(key_str):
                out[k] = "[REDACTED]"
            else:
                out[k] = scrub_secrets(v)
        return out
    if isinstance(obj, list):
        return [scrub_secrets(item) for item in obj]
    if isinstance(obj, str):
        return _scrub_string(obj)
    return obj


def _canonical_hash(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_backoff_delay(
    attempt: int,
    *,
    base_seconds: float = 0.5,
    max_seconds: float = 8.0,
    retry_after: float | None = None,
    jitter: float | None = None,
) -> float:
    """Exponential backoff with jitter honoring Retry-After for transient 429/529/5xx errors."""
    if attempt < 0:
        raise ValueError("attempt must be >= 0")
    if retry_after is not None and retry_after > 0:
        return round(min(retry_after, max_seconds), 4)
    raw = min(base_seconds * (2 ** attempt), max_seconds)
    factor = random.uniform(0.5, 1.0) if jitter is None else max(0.0, min(1.0, jitter))
    return round(raw * factor, 4)


class IdempotencyStore:
    """Prevents duplicate writes across retries and server restarts (SQLite-backed when db_path is given)."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path
        self._memory: dict[tuple[str, str], tuple[str, dict[str, Any]]] = {}
        if self._db_path is not None:
            self._init_db()

    def _connect(self) -> sqlite3.Connection:
        assert self._db_path is not None
        return sqlite3.connect(self._db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS mcp_idempotency (
                    tool_name TEXT NOT NULL,
                    idem_key TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    PRIMARY KEY (tool_name, idem_key)
                )
                """
            )
            conn.commit()

    def lookup(self, tool_name: str, key: str, args: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
        payload_hash = _canonical_hash(args)
        if self._db_path is not None:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload_hash, result_json FROM mcp_idempotency WHERE tool_name = ? AND idem_key = ?",
                    (tool_name, key),
                ).fetchone()
            if row is None:
                return "miss", None
            stored_hash, result_json = row
            if stored_hash != payload_hash:
                return "conflict", None
            return "hit", json.loads(result_json)

        record = self._memory.get((tool_name, key))
        if record is None:
            return "miss", None
        stored_hash, stored_result = record
        if stored_hash != payload_hash:
            return "conflict", None
        return "hit", stored_result

    def store(self, tool_name: str, key: str, args: dict[str, Any], result: dict[str, Any]) -> None:
        payload_hash = _canonical_hash(args)
        if self._db_path is not None:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO mcp_idempotency (tool_name, idem_key, payload_hash, result_json)
                    VALUES (?, ?, ?, ?)
                    """,
                    (tool_name, key, payload_hash, json.dumps(result, ensure_ascii=False)),
                )
                conn.commit()
            return
        self._memory[(tool_name, key)] = (payload_hash, result)


class LoopGuard:
    """Blocks repeated identical tool calls in a sliding window (consecutive or alternating A-B-A-B)."""

    def __init__(self, max_identical: int = 3, window_size: int = 10) -> None:
        self.max_identical = max(1, max_identical)
        self._history: deque[str] = deque(maxlen=max(self.max_identical + 1, window_size))

    def check_and_record(self, tool_name: str, args: dict[str, Any]) -> str | None:
        sig = _canonical_hash({"tool": tool_name, "args": args})
        self._history.append(sig)
        count = sum(1 for item in self._history if item == sig)
        if count > self.max_identical:
            return (
                f"Infinite-loop guard triggered: identical call to '{tool_name}' "
                f"seen {count} times in last {len(self._history)} calls (limit {self.max_identical})."
            )
        return None
