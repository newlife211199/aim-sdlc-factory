"""Context budget manager: prompt-cache prefix, stale clearing, and compaction (A05, AG05)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any


def estimate_tokens(obj: Any) -> int:
    """Deterministic offline token approximation (~4 chars/token)."""
    if isinstance(obj, str):
        text = obj
    else:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return max(1, (len(text) + 3) // 4) if text else 0


@dataclass
class CompactionReport:
    tokens_before: int
    tokens_after: int
    cleared_tool_results: int
    compacted_messages: int
    prefix_cache_key: str
    goal_restated: bool


class ContextManager:
    """Keeps system+tools prefix immutable for prompt caching and compacts near 75% full."""

    def __init__(
        self,
        *,
        system_prompt: str,
        tools: list[dict[str, Any]],
        context_limit_tokens: int = 4000,
        compact_threshold: float = 0.75,
        keep_recent_messages: int = 4,
    ) -> None:
        self.system_prompt = system_prompt
        self.tools = tools
        self.context_limit_tokens = context_limit_tokens
        self.compact_threshold = compact_threshold
        self.keep_recent_messages = keep_recent_messages
        self.prefix_cache_key = self._compute_prefix_key()

    def _compute_prefix_key(self) -> str:
        raw = json.dumps(
            {"system": self.system_prompt, "tools": self.tools},
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def measure(self, messages: list[dict[str, Any]]) -> int:
        return (
            estimate_tokens(self.system_prompt)
            + estimate_tokens(self.tools)
            + estimate_tokens(messages)
        )

    def should_compact(self, messages: list[dict[str, Any]]) -> bool:
        return self.measure(messages) >= int(self.context_limit_tokens * self.compact_threshold)

    def clear_stale_tool_results(self, messages: list[dict[str, Any]]) -> int:
        """Replace older tool_result payloads with concise tombstones while keeping recent turns."""
        cutoff = max(0, len(messages) - self.keep_recent_messages)
        cleared = 0
        for idx in range(cutoff):
            msg = messages[idx]
            content = msg.get("content")
            if isinstance(content, list):
                new_blocks: list[dict[str, Any]] = []
                for block in content:
                    if (
                        isinstance(block, dict)
                        and block.get("type") == "tool_result"
                        and "[cleared stale tool_result" not in str(block.get("content", ""))
                        and len(str(block.get("content", ""))) > 80
                    ):
                        tombstone = (
                            f"[cleared stale tool_result id={block.get('tool_use_id')} "
                            f"orig_bytes={len(str(block.get('content', '')))}]"
                        )
                        new_blocks.append({**block, "content": tombstone})
                        cleared += 1
                    else:
                        new_blocks.append(block)
                msg["content"] = new_blocks
        return cleared

    def compact(
        self,
        messages: list[dict[str, Any]],
        *,
        goal: str,
        decisions: list[str],
        force: bool = False,
    ) -> CompactionReport | None:
        if not force and not self.should_compact(messages):
            return None
        before = self.measure(messages)
        cleared = self.clear_stale_tool_results(messages)

        compacted_count = 0
        if len(messages) > self.keep_recent_messages:
            old = messages[: -self.keep_recent_messages]
            recent = messages[-self.keep_recent_messages :]
            compacted_count = len(old)
            summary_lines = [
                f"[CONTEXT COMPACTION] Restated goal: {goal}",
                f"Compacted messages: {compacted_count} | Stale tool results cleared: {cleared}",
            ]
            if decisions:
                summary_lines.append("Key decisions (persisted to state file):")
                for dec in decisions[-5:]:
                    summary_lines.append(f"- {dec}")
            summary_msg = {"role": "user", "content": "\n".join(summary_lines)}
            messages[:] = [summary_msg, *recent]

        after = self.measure(messages)
        return CompactionReport(
            tokens_before=before,
            tokens_after=after,
            cleared_tool_results=cleared,
            compacted_messages=compacted_count,
            prefix_cache_key=self.prefix_cache_key,
            goal_restated=True,
        )
