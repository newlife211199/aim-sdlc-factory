"""Evaluation Gateway & L3a Production Readiness controls for Video Factory Studio.

Enforces the cross-cutting roadmap standards (`x1-gateway-standard` & `L3a specialist`):
- Live kill switch (env `VIDEO_TOOL_KILL_SWITCH=1` OR `<DATA>/kill_switch.json`), fail-closed.
- Explicit Retry Decision Table (`RETRY_POLICY`) separating transient vs permanent errors.
- Run-level Retry Budget (`RunRetryBudget`) capping extra retries per run.
- Secret-scrubbed JSONL Observability traces (`<DATA>/traces/studio-traces.jsonl`) with
  `trace_id`, `model_id`, `prompt_version`, `prompt_hash`, `duration_ms`, `retries_used`.
- Observed metrics aggregation (`summarize_metrics`) feeding `GET /api/system/metrics`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
import uuid
from collections import Counter
from typing import Any

OWNER = os.environ.get("VIDEO_TOOL_OWNER", "newlife211199 (AIM SDLC Factory maintainer)")
KILL_SWITCH_ENV = "VIDEO_TOOL_KILL_SWITCH"
KILL_SWITCH_FILE = "kill_switch.json"
TRACE_REL_PATH = os.path.join("traces", "studio-traces.jsonl")
TRACE_LOCK = threading.Lock()
PROMPT_VERSION = "studio-script-v1.0"

_SECRET_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|gh[pousr]_[A-Za-z0-9]{12,}|Bearer\s+[A-Za-z0-9._-]+)"
)

try:
    from mcp_server.permissions import scrub_secrets as _mcp_scrub_secrets
except Exception:
    _mcp_scrub_secrets = None


def scrub_value(value: Any) -> Any:
    if _mcp_scrub_secrets is not None:
        return _mcp_scrub_secrets(value)
    if isinstance(value, str):
        return _SECRET_RE.sub("[REDACTED]", value)
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if re.search(r"api_?key|secret|password|authorization", str(k), re.I) else scrub_value(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [scrub_value(v) for v in value]
    return value


def prompt_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


class RunRetryBudget:
    """Thread-safe run-level retry budget preventing retry storms (x1-gateway-standard)."""

    def __init__(self, planned_calls: int, max_extra_ratio: float = 0.20, min_retries: int = 2, max_retries: int | None = None):
        self.planned_calls = max(1, int(planned_calls))
        computed = max(int(min_retries), int(math.ceil(self.planned_calls * float(max_extra_ratio))))
        self.max_retries = int(max_retries) if max_retries is not None else computed
        self.used_retries = 0
        self._lock = threading.Lock()

    def consume_retry(self) -> bool:
        with self._lock:
            if self.used_retries >= self.max_retries:
                return False
            self.used_retries += 1
            return True

    def summary(self) -> dict[str, int]:
        with self._lock:
            return {
                "planned_calls": self.planned_calls,
                "max_retries": self.max_retries,
                "used_retries": self.used_retries,
            }


PINNED_MODELS: dict[str, str] = {
    "script_model": "sonnet",
    "museai_model": "sonnet",
    "edge_tts_default": os.environ.get("VIDEO_TOOL_EDGE_VOICE", "vi-VN-NamMinhNeural"),
    "agy_model_default": "cli-default (configurable in Settings)",
    "video_spec": "1080x1920@30fps H.264/yuv420p AAC 44.1kHz stereo",
}

SLOS: dict[str, Any] = {
    "render_6_scenes_local_s_p95": 300,
    "voice_rebuild_only_s_p95": 60,
    "music_remix_s_p95": 20,
    "qc_resolution_target": "1080x1920",
    "qc_max_flat_scenes": 1,
    "max_job_runtime_museai_s": 1800,
    "max_voice_tts_timeout_s": 120,
}

# Explicit Retry Decision Table (x1-gateway-standard)
RETRY_POLICY: dict[str, dict[str, Any]] = {
    "transient_tts": {
        "max_attempts": 3,
        "backoff_s": [1.5, 3.0],
        "jitter": True,
        "fallback": "sentence_split_concat_then_silent_sample_qc_warn",
        "on_exhausted": "fallback_silent_sample_and_flag_qc_warn",
        "code_ref": "render/voice.py:make_voice",
    },
    "transient_ai_provider": {
        "max_attempts": 2,
        "backoff_s": [1.0],
        "jitter": False,
        "on_exhausted": "fail_visible_with_stderr",
        "code_ref": "app/ai_provider.py / render/ai_provider.py",
    },
    "permanent_bad_input": {
        "max_attempts": 1,
        "backoff_s": [],
        "on_exhausted": "fail_fast_http_400_or_409",
        "code_ref": "backend/app.py",
    },
    "missing_binary_or_segs": {
        "max_attempts": 1,
        "backoff_s": [],
        "on_exhausted": "fail_fast_http_409",
        "code_ref": "backend/app.py:post_project_voice_rebuild",
    },
    "user_cancelled_or_kill_switch": {
        "max_attempts": 0,
        "backoff_s": [],
        "on_exhausted": "halt_immediately_http_503_or_cancelled",
        "code_ref": "render/jobctl.py / render/gateway.py",
    },
    "irreversible_external_publish": {
        "max_attempts": 1,
        "backoff_s": [],
        "on_exhausted": "halt_and_report_to_human_no_blind_retry",
        "code_ref": "backend/app.py:publish_now",
    },
}

ROLLBACK: dict[str, str] = {
    "video_output": "POST /api/projects/{pid}/versions/{vid}/restore (per-video version history)",
    "code_release": "git revert <commit> && ./run.sh 8090 (previous commit verified in CI)",
    "emergency_stop": "POST /api/system/kill-switch {\"enabled\": true, \"reason\": \"...\"} or VIDEO_TOOL_KILL_SWITCH=1",
}


def _kill_path(data_dir: str) -> str:
    return os.path.join(data_dir, KILL_SWITCH_FILE)


def _trace_path(data_dir: str) -> str:
    return os.path.join(data_dir, TRACE_REL_PATH)


def append_trace_event(
    data_dir: str,
    *,
    event: str,
    status: str,
    trace_id: str | None = None,
    job_id: str = "",
    project_id: str = "",
    step: str = "",
    model_id: str = "",
    prompt_version: str = PROMPT_VERSION,
    prompt_text_hash: str = "",
    duration_ms: float | None = None,
    retries_used: int = 0,
    error_kind: str = "",
    detail: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append one secret-scrubbed observability span to `<data_dir>/traces/studio-traces.jsonl`."""
    span: dict[str, Any] = {
        "ts": round(time.time(), 3),
        "trace_id": trace_id or uuid.uuid4().hex[:16],
        "job_id": job_id,
        "project_id": project_id,
        "step": step,
        "event": event,
        "status": status,
        "model_id": model_id,
        "prompt_version": prompt_version,
        "prompt_hash": prompt_text_hash,
        "duration_ms": round(float(duration_ms), 1) if duration_ms is not None else None,
        "retries_used": int(retries_used),
        "error_kind": error_kind,
        "detail": str(detail or "")[:400],
    }
    if extra:
        span["extra"] = extra
    clean = scrub_value(span)
    path = _trace_path(data_dir)
    try:
        with TRACE_LOCK:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(clean, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return clean


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(math.ceil(pct * len(sorted_vals))) - 1))
    return sorted_vals[idx]


def summarize_metrics(data_dir: str, limit: int = 500) -> dict[str, Any]:
    """Compute observed latency, success, retry, and failure-taxonomy metrics from JSONL traces."""
    path = _trace_path(data_dir)
    spans: list[dict[str, Any]] = []
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()[-max(1, int(limit)):]
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                try:
                    spans.append(json.loads(line))
                except ValueError:
                    continue
        except OSError:
            spans = []

    run_spans = [s for s in spans if s.get("event") in ("pipeline_run", "voice_rebuild") and s.get("status") in ("done", "warn", "failed", "blocked")]
    completed = [s for s in run_spans if s.get("status") in ("done", "warn")]
    failed = [s for s in run_spans if s.get("status") == "failed"]
    blocked = [s for s in run_spans if s.get("status") == "blocked"]
    silent_warns = [s for s in run_spans if s.get("status") == "warn"]
    durs = sorted(float(s["duration_ms"]) / 1000.0 for s in run_spans if s.get("duration_ms") is not None)
    retries = sum(int(s.get("retries_used") or 0) for s in run_spans)
    failures = Counter(str(s.get("error_kind") or "unknown") for s in failed + blocked)
    return {
        "trace_file": os.path.relpath(path, data_dir),
        "total_spans": len(spans),
        "total_runs": len(run_spans),
        "completed_runs": len(completed),
        "failed_runs": len(failed),
        "blocked_runs": len(blocked),
        "silent_voice_runs": len(silent_warns),
        "success_rate": round(len(completed) / len(run_spans), 4) if run_spans else None,
        "avg_duration_s": round(sum(durs) / len(durs), 2) if durs else None,
        "p95_duration_s": round(_percentile(durs, 0.95), 2) if durs else None,
        "total_retries": retries,
        "failure_taxonomy": dict(failures),
        "recent_spans": spans[-10:],
    }


def kill_switch_state(data_dir: str) -> dict[str, Any]:
    """Read live kill-switch state from env or `<data_dir>/kill_switch.json`. Fail-closed on corrupt file."""
    env_val = str(os.environ.get(KILL_SWITCH_ENV, "")).strip().lower()
    if env_val in ("1", "true", "yes", "on"):
        return {
            "enabled": True,
            "source": f"env:{KILL_SWITCH_ENV}",
            "reason": f"{KILL_SWITCH_ENV} is enabled",
            "updated_at": None,
        }
    path = _kill_path(data_dir)
    if not os.path.isfile(path):
        return {"enabled": False, "source": "default", "reason": "", "updated_at": None}
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        if not isinstance(doc, dict):
            raise ValueError("kill_switch.json must be a JSON object")
        return {
            "enabled": bool(doc.get("enabled", False)),
            "source": "file:kill_switch.json",
            "reason": str(doc.get("reason") or ""),
            "updated_at": doc.get("updated_at"),
        }
    except (OSError, ValueError) as exc:
        # Fail closed when kill-switch config is unreadable/corrupted
        return {
            "enabled": True,
            "source": "file:kill_switch.json (corrupt-fail-closed)",
            "reason": f"Unreadable kill switch file: {exc}",
            "updated_at": None,
        }


def set_kill_switch(data_dir: str, enabled: bool, reason: str = "") -> dict[str, Any]:
    """Atomically write `<data_dir>/kill_switch.json` and return resulting state."""
    os.makedirs(data_dir, exist_ok=True)
    path = _kill_path(data_dir)
    payload = {
        "enabled": bool(enabled),
        "reason": str(reason or "").strip()[:300],
        "updated_at": round(time.time(), 3),
    }
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return {
        "enabled": payload["enabled"],
        "source": "file:kill_switch.json",
        "reason": payload["reason"],
        "updated_at": payload["updated_at"],
    }


def retry_decision(error_kind: str) -> dict[str, Any]:
    """Look up retry policy deterministically; unknown error classes fail fast (no blind retry)."""
    return dict(
        RETRY_POLICY.get(
            error_kind,
            {
                "max_attempts": 1,
                "backoff_s": [],
                "on_exhausted": "fail_fast_unknown_error_class",
                "code_ref": "render/gateway.py:retry_decision",
            },
        )
    )


def build_readiness_snapshot(data_dir: str, running_jobs: int = 0) -> dict[str, Any]:
    """Return L3a production readiness snapshot for `/api/system/readiness`."""
    ks = kill_switch_state(data_dir)
    metrics = summarize_metrics(data_dir)
    return {
        "ok": not ks["enabled"],
        "status": "halted_by_kill_switch" if ks["enabled"] else "ready",
        "owner": OWNER,
        "running_jobs": int(running_jobs),
        "kill_switch": ks,
        "pinned_models": PINNED_MODELS,
        "slos": SLOS,
        "retry_policy": RETRY_POLICY,
        "rollback": ROLLBACK,
        "metrics_summary": {k: v for k, v in metrics.items() if k != "recent_spans"},
        "docs": {
            "compliance_index": "docs/roadmap-compliance/README.md",
            "architecture_x3": "docs/roadmap-compliance/x3-architecture.md",
            "pattern_chooser_x2": "docs/roadmap-compliance/x2-pattern-chooser.md",
            "gateway_standard_x1": "docs/roadmap-compliance/x1-gateway-standard.md",
            "architect_principles": "docs/roadmap-compliance/architect-principles.md",
            "l3a_readiness": "docs/roadmap-compliance/l3a-readiness.md",
            "mock_project_brief": "docs/mock-project/brief.md",
            "demo_interview_guide": "docs/mock-project/demo-interview-guide.md",
        },
    }
