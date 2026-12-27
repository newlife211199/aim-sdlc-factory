"""Pluggable AI provider adapters (local CLIs, REST APIs, and deterministic mock)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping

from app.doctor import find_binary
from app.secrets import scrub_text

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class AIProviderError(RuntimeError):
    """Raised when an AI provider fails, times out, or violates output schema."""

    def __init__(self, message: str, *, code: str = "provider_error") -> None:
        super().__init__(scrub_text(message))
        self.code = code


def _escape_boundary(text: str, tag: str) -> str:
    return text.replace(f"</{tag}>", f"&lt;/{tag}&gt;")


def wrap_xml_prompt(
    system: str,
    request: str,
    schema: dict[str, Any],
    feedback: str = "",
) -> str:
    parts = [
        "<system_instructions>\n" + system.strip() + "\n</system_instructions>",
        "<user_request>\n" + _escape_boundary(request.strip(), "user_request") + "\n</user_request>",
        "<output_schema>\n" + json.dumps(schema, ensure_ascii=False, indent=2) + "\n</output_schema>",
    ]
    if feedback.strip():
        parts.append(
            "<validation_feedback>\n"
            + _escape_boundary(feedback.strip(), "validation_feedback")
            + "\n</validation_feedback>"
        )
    parts.append("Chỉ trả về JSON object hợp lệ khớp output_schema, không giải thích thêm.")
    return "\n\n".join(parts)


def strip_json_fence(text: str) -> dict[str, Any]:
    raw = str(text or "").strip()
    if not raw:
        raise AIProviderError("AI trả về chuỗi rỗng.", code="invalid_json")
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass
    match = _FENCE_RE.search(raw)
    if match:
        try:
            parsed = json.loads(match.group(1))
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    start, end = raw.find("{"), raw.rfind("}")
    if 0 <= start < end:
        try:
            parsed = json.loads(raw[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    raise AIProviderError("AI trả về dữ liệu không đúng định dạng JSON object.", code="invalid_json")


class AIProvider:
    name: str = "base"

    def generate_json(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        *,
        timeout: int = 90,
    ) -> dict[str, Any]:
        raise NotImplementedError


class MockAIProvider(AIProvider):
    """Deterministic provider for offline unit tests and CI."""

    name = "mock"

    def __init__(
        self,
        responses: list[dict[str, Any]] | None = None,
        handler: Callable[[str, str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    def generate_json(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        *,
        timeout: int = 90,
    ) -> dict[str, Any]:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema, "timeout": timeout})
        if self._handler is not None:
            return self._handler(system, prompt, schema)
        if not self._responses:
            raise AIProviderError("MockAIProvider đã hết dữ liệu trả lời.", code="mock_exhausted")
        return self._responses.pop(0)


class ClaudeCLIProvider(AIProvider):
    """Calls local `claude -p` CLI without requiring paid API keys."""

    name = "claude"

    def __init__(self, binary: str, model: str = "sonnet") -> None:
        self.binary = binary
        self.model = model

    def generate_json(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        *,
        timeout: int = 90,
    ) -> dict[str, Any]:
        cmd = [
            self.binary,
            "-p",
            "--model",
            self.model,
            "--system-prompt",
            system,
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(schema),
            "--no-session-persistence",
        ]
        try:
            proc = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                cwd=tempfile.gettempdir(),
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AIProviderError(f"Claude CLI quá thời gian chờ ({timeout}s).", code="timeout") from exc
        except OSError as exc:
            raise AIProviderError(f"Không chạy được Claude CLI: {exc}", code="cli_error") from exc

        if proc.returncode != 0 and not proc.stdout.strip():
            raise AIProviderError(
                f"Claude CLI lỗi (mã {proc.returncode}): {(proc.stderr or '')[-300:].strip()}",
                code="cli_error",
            )
        envelope = strip_json_fence(proc.stdout)
        if envelope.get("is_error"):
            raise AIProviderError(
                f"Claude CLI báo lỗi: {str(envelope.get('result') or '')[:300]}",
                code="cli_error",
            )
        if isinstance(envelope.get("structured_output"), dict):
            return envelope["structured_output"]
        if isinstance(envelope.get("result"), str):
            return strip_json_fence(envelope["result"])
        return envelope


class AgyCLIProvider(AIProvider):
    """Calls local `agy -p` CLI without requiring paid API keys."""

    name = "agy"

    def __init__(self, binary: str, model: str = "") -> None:
        self.binary = binary
        self.model = model.strip()

    def generate_json(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        *,
        timeout: int = 90,
    ) -> dict[str, Any]:
        cmd = [
            self.binary,
            "-p",
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(schema),
            "--disable-slash-commands",
            "--sandbox",
        ]
        if self.model:
            cmd.extend(["--model", self.model])
        full_prompt = wrap_xml_prompt(system, prompt, schema)
        try:
            proc = subprocess.run(
                cmd,
                input=full_prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout,
                cwd=tempfile.gettempdir(),
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AIProviderError(f"Antigravity CLI quá thời gian chờ ({timeout}s).", code="timeout") from exc
        except OSError as exc:
            raise AIProviderError(f"Không chạy được Antigravity CLI: {exc}", code="cli_error") from exc

        if proc.returncode != 0 and not proc.stdout.strip():
            raise AIProviderError(
                f"Antigravity CLI lỗi (mã {proc.returncode}): {(proc.stderr or '')[-300:].strip()}",
                code="cli_error",
            )
        envelope = strip_json_fence(proc.stdout)
        if envelope.get("is_error") or str(envelope.get("status") or "").lower() in ("error", "failed"):
            raise AIProviderError(
                f"Antigravity CLI báo lỗi: {str(envelope.get('error') or envelope.get('result') or '')[:300]}",
                code="cli_error",
            )
        if isinstance(envelope.get("structured_output"), dict):
            return envelope["structured_output"]
        for key in ("response", "result", "output", "text"):
            val = envelope.get(key)
            if isinstance(val, dict):
                return val
            if isinstance(val, str) and val.strip():
                return strip_json_fence(val)
        return envelope


class GeminiHTTPProvider(AIProvider):
    """Stdlib REST client for Gemini generateContent API."""

    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.0-flash") -> None:
        self.api_key = api_key
        self.model = model

    def generate_json(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        *,
        timeout: int = 90,
    ) -> dict[str, Any]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": wrap_xml_prompt(system, prompt, schema)}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise AIProviderError(f"Gemini API HTTP {exc.code}.", code="http_error") from exc
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise AIProviderError(f"Lỗi kết nối Gemini API: {exc}", code="http_error") from exc
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("Phản hồi Gemini API không đúng cấu trúc.", code="invalid_json") from exc
        return strip_json_fence(text)


class OpenAICompatProvider(AIProvider):
    """Stdlib REST client for OpenAI, OpenRouter, or local Ollama `/v1/chat/completions`."""

    name = "openai-compat"

    def __init__(self, base_url: str, model: str, api_key: str = "") -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key

    def generate_json(
        self,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        *,
        timeout: int = 90,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": wrap_xml_prompt(system, prompt, schema)},
            ],
            "temperature": 0.4,
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise AIProviderError(f"OpenAI-compatible API HTTP {exc.code}.", code="http_error") from exc
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise AIProviderError(f"Lỗi kết nối OpenAI-compatible API: {exc}", code="http_error") from exc
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("Phản hồi OpenAI-compatible API không đúng cấu trúc.", code="invalid_json") from exc
        return strip_json_fence(text)


def resolve_provider(
    name: str = "auto",
    env: Mapping[str, str] | None = None,
) -> AIProvider:
    """Resolve an AIProvider instance by name or auto-detect from environment/local CLIs."""
    source_env = os.environ if env is None else env
    choice = (name or source_env.get("VIDEO_FACTORY_AI_PROVIDER") or "auto").strip().lower()
    if choice == "mock":
        return MockAIProvider()
    if choice == "auto":
        for candidate in ("claude", "agy", "gemini", "openai-compat"):
            try:
                return resolve_provider(candidate, env=source_env)
            except AIProviderError:
                continue
        raise AIProviderError(
            "Không tìm thấy AI provider khả dụng. Hãy cài `claude`/`agy` CLI hoặc đặt GEMINI_API_KEY / AI_API_BASE_URL+AI_MODEL.",
            code="no_provider",
        )
    if choice == "claude":
        binary = find_binary("claude", "CLAUDE_BIN", source_env)
        if not binary:
            raise AIProviderError("Chưa tìm thấy `claude` CLI trên máy.", code="missing_cli")
        return ClaudeCLIProvider(binary=binary, model=source_env.get("CLAUDE_MODEL") or "sonnet")
    if choice == "agy":
        binary = find_binary("agy", "AGY_BIN", source_env)
        if not binary:
            raise AIProviderError("Chưa tìm thấy `agy` CLI trên máy.", code="missing_cli")
        return AgyCLIProvider(binary=binary, model=source_env.get("AGY_MODEL") or "")
    if choice == "gemini":
        key = str(source_env.get("GEMINI_API_KEY") or "").strip()
        if not key:
            raise AIProviderError("Thiếu biến môi trường GEMINI_API_KEY.", code="missing_key")
        return GeminiHTTPProvider(api_key=key, model=source_env.get("GEMINI_MODEL") or "gemini-2.0-flash")
    if choice == "openai-compat":
        base_url = str(source_env.get("AI_API_BASE_URL") or "").strip()
        model = str(source_env.get("AI_MODEL") or "").strip()
        if not base_url or not model:
            raise AIProviderError(
                "Cần đặt cả AI_API_BASE_URL và AI_MODEL cho provider openai-compat.",
                code="missing_config",
            )
        return OpenAICompatProvider(
            base_url=base_url,
            model=model,
            api_key=str(source_env.get("AI_API_KEY") or "").strip(),
        )
    raise AIProviderError(f"AI provider không được hỗ trợ: {choice}", code="unknown_provider")


def generate_validated_json(
    provider: AIProvider,
    system: str,
    prompt: str,
    schema: dict[str, Any],
    validator: Callable[[dict[str, Any]], list[str]],
    *,
    max_retries: int = 2,
    timeout: int = 90,
) -> tuple[dict[str, Any], int]:
    """Call provider up to `max_retries + 1` times, feeding validation errors back each retry."""
    feedback = ""
    last_errors: list[str] = []
    total_attempts = max(1, max_retries + 1)
    for attempt in range(1, total_attempts + 1):
        full_prompt = prompt if not feedback else f"{prompt}\n\nLỗi cần sửa từ lần trước:\n{feedback}"
        try:
            data = provider.generate_json(system, full_prompt, schema, timeout=timeout)
        except AIProviderError as exc:
            if exc.code == "invalid_json" and attempt < total_attempts:
                feedback = str(exc)
                last_errors = [feedback]
                continue
            raise
        errors = validator(data)
        if not errors:
            return data, attempt
        last_errors = errors
        feedback = "\n".join(f"- {err}" for err in errors)
    raise AIProviderError(
        f"AI trả JSON không hợp lệ sau {total_attempts} lần thử: {'; '.join(last_errors)}",
        code="validation_failed",
    )
