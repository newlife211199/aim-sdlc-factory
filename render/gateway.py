"""Evaluation Gateway & L3a Production Readiness controls for Video Factory Studio.

Enforces the cross-cutting roadmap standards (`x1-gateway-standard` & `L3a specialist`):
- Live kill switch (env `VIDEO_TOOL_KILL_SWITCH=1` OR `<DATA>/kill_switch.json`), fail-closed.
- Explicit Retry Decision Table (`RETRY_POLICY`) separating transient vs permanent errors.
- Pinned default model/engine identifiers, SLO targets, owner, and rollback paths.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

OWNER = os.environ.get("VIDEO_TOOL_OWNER", "newlife211199 (AIM SDLC Factory maintainer)")
KILL_SWITCH_ENV = "VIDEO_TOOL_KILL_SWITCH"
KILL_SWITCH_FILE = "kill_switch.json"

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
        "on_exhausted": "fallback_silent_sample_and_flag_qc_warn",
        "code_ref": "render/voice.py:make_voice",
    },
    "transient_ai_provider": {
        "max_attempts": 2,
        "backoff_s": [1.0],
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
        "docs": {
            "compliance_index": "docs/roadmap-compliance/README.md",
            "architecture_x3": "docs/roadmap-compliance/x3-architecture.md",
            "pattern_chooser_x2": "docs/roadmap-compliance/x2-pattern-chooser.md",
            "gateway_standard_x1": "docs/roadmap-compliance/x1-gateway-standard.md",
            "architect_principles": "docs/roadmap-compliance/architect-principles.md",
            "l3a_readiness": "docs/roadmap-compliance/l3a-readiness.md",
        },
    }
