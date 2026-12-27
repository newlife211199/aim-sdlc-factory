"""Core Mini Video Factory service: state machine, per-project locking, background jobs, and human gate."""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from app.ai_provider import AIProvider, AIProviderError, resolve_provider
from app.db import Database
from app.doctor import find_binary, find_vietnamese_font, is_cairosvg_available, run_doctor
from app.pipeline.decompose import MAX_VIDEOS_PER_BATCH, PALETTE_NAMES, RENDER_MODES, decompose_request
from app.pipeline.qc import run_qc
from app.pipeline.render import render_video
from app.pipeline.scenes import build_scenes
from app.pipeline.script import generate_script, normalize_script, validate_script
from app.pipeline.voice import synthesize_voice
from app.secrets import scrub_secrets, scrub_text

PROJECT_ID_RE = re.compile(r"\AVID-\d{3,}\Z")
_ASCII_DIGITS_RE = re.compile(r"\d+", re.ASCII)
PIPELINE_STEPS = ("script", "scenes", "voice", "render", "qc")
PROJECT_STATES = (
    "queued",
    "scripting",
    "scenes",
    "voicing",
    "rendering",
    "qc",
    "in_review",
    "approved",
    "rework",
    "failed",
)

_STEP_TO_STATE = {
    "script": "scripting",
    "scenes": "scenes",
    "voice": "voicing",
    "render": "rendering",
    "qc": "qc",
}


class FactoryError(ValueError):
    """Domain error carrying an HTTP-friendly status code."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(scrub_text(message))
        self.status_code = status_code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_json(raw: str | None) -> Any:
    if not raw:
        return None
    return json.loads(raw)


class VideoFactory:
    """Thread-safe service coordinating batches, sub-projects, background pipeline jobs, and review gates."""

    def __init__(
        self,
        db_path: Path,
        projects_dir: Path,
        *,
        provider_factory: Callable[[str], AIProvider] | None = None,
        cairo_checker: Callable[[], bool] | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self.db = Database(Path(db_path))
        self.projects_dir = Path(projects_dir)
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._env = os.environ if env is None else env
        self._provider_factory = provider_factory or (lambda name: resolve_provider(name, env=self._env))
        self._cairo_checker = cairo_checker or is_cairosvg_available
        self._locks_guard = threading.Lock()
        self._id_lock = threading.Lock()
        self._project_locks: dict[str, threading.Lock] = {}

    def _get_lock(self, project_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._project_locks.get(project_id)
            if lock is None:
                lock = threading.Lock()
                self._project_locks[project_id] = lock
            return lock

    def _log(self, project_id: str, actor: str, event_type: str, message: str) -> None:
        self.db.execute(
            "INSERT INTO events (project_id, actor, event_type, message, created_at) VALUES (?, ?, ?, ?, ?)",
            (project_id, actor, event_type, scrub_text(message), _now()),
        )

    def _project_dir(self, project_id: str) -> Path:
        if not PROJECT_ID_RE.match(project_id):
            raise FactoryError("Mã dự án không hợp lệ.", status_code=403)
        return self.projects_dir / project_id

    def health(self) -> dict[str, Any]:
        return run_doctor(env=self._env)

    def _serialize_job(self, row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "from_step": row["from_step"],
            "status": row["status"],
            "current_step": row["current_step"],
            "completed_steps": _load_json(row["completed_steps_json"]) or [],
            "step_progress": _load_json(row["step_progress_json"]) or {},
            "attempt": row["attempt"],
            "error_message": row["error_message"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "created_at": row["created_at"],
        }

    def _serialize_project(self, row: Any, *, include_events: bool = False) -> dict[str, Any]:
        job_row = self.db.fetchone(
            "SELECT * FROM jobs WHERE project_id = ? ORDER BY rowid DESC LIMIT 1",
            (row["id"],),
        )
        item: dict[str, Any] = {
            "id": row["id"],
            "batch_id": row["batch_id"],
            "position": row["position"],
            "title": row["title"],
            "status": row["status"],
            "render_mode": row["render_mode"],
            "palette": row["palette"],
            "voice": row["voice"],
            "ai_provider": row["ai_provider"],
            "voice_status": row["voice_status"],
            "duration_s": row["duration_s"],
            "qc_passed": bool(row["qc_passed"]) if row["qc_passed"] is not None else None,
            "reviewer": row["reviewer"],
            "review_note": row["review_note"],
            "error_message": row["error_message"],
            "brief": _load_json(row["brief_json"]),
            "script": _load_json(row["script_json"]),
            "scenes": _load_json(row["scenes_json"]),
            "qc": _load_json(row["qc_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "scripted_at": row["scripted_at"],
            "scenes_at": row["scenes_at"],
            "voiced_at": row["voiced_at"],
            "rendered_at": row["rendered_at"],
            "qc_at": row["qc_at"],
            "reviewed_at": row["reviewed_at"],
            "latest_job": self._serialize_job(job_row) if job_row else None,
        }
        if include_events:
            ev_rows = self.db.fetchall(
                "SELECT actor, event_type, message, created_at FROM events WHERE project_id = ? ORDER BY id DESC",
                (row["id"],),
            )
            item["events"] = [dict(r) for r in ev_rows]
        return item

    def create_batch(
        self,
        payload: dict[str, Any],
        *,
        auto_run: bool = False,
        sync: bool = False,
        actor: str = "user",
    ) -> dict[str, Any]:
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            raise FactoryError("Yêu cầu tạo video không được để trống.", status_code=400)
        render_mode = str(payload.get("render_mode") or "card").strip().lower()
        palette = str(payload.get("palette") or "cream").strip().lower()
        voice = str(payload.get("voice") or self._env.get("EDGE_VOICE") or "vi-VN-NamMinhNeural").strip()
        ai_provider = str(payload.get("ai_provider") or self._env.get("VIDEO_FACTORY_AI_PROVIDER") or "auto").strip().lower()
        raw_max_videos = payload.get("max_videos")
        if raw_max_videos is None or raw_max_videos == "":
            max_videos = 3
        elif isinstance(raw_max_videos, bool):
            raise FactoryError("max_videos phải là số nguyên 1..5.", status_code=400)
        elif isinstance(raw_max_videos, int):
            max_videos = raw_max_videos
        elif isinstance(raw_max_videos, str) and _ASCII_DIGITS_RE.fullmatch(raw_max_videos):
            max_videos = int(raw_max_videos)
        else:
            raise FactoryError("max_videos phải là số nguyên 1..5.", status_code=400)

        if render_mode not in RENDER_MODES:
            raise FactoryError(f"render_mode phải là: {', '.join(RENDER_MODES)}.", status_code=400)
        if palette not in PALETTE_NAMES:
            raise FactoryError(f"palette phải là: {', '.join(PALETTE_NAMES)}.", status_code=400)
        if max_videos < 1 or max_videos > MAX_VIDEOS_PER_BATCH:
            raise FactoryError(f"max_videos phải trong khoảng 1..{MAX_VIDEOS_PER_BATCH}.", status_code=400)

        defaults = {
            "render_mode": render_mode,
            "palette": palette,
            "voice": voice,
            "ai_provider": ai_provider,
        }
        try:
            provider = self._provider_factory(ai_provider)
            briefs = decompose_request(prompt, defaults, provider, max_videos=max_videos)
        except AIProviderError as exc:
            status = 422 if exc.code == "validation_failed" else 502
            raise FactoryError(str(exc), status_code=status) from exc
        except ValueError as exc:
            raise FactoryError(str(exc), status_code=400) from exc

        now = _now()
        created_projects: list[tuple[str, dict[str, Any]]] = []
        with self._id_lock:
            batch_id = self.db.next_id("BATCH", "batches")
            self.db.execute(
                """
                INSERT INTO batches (id, prompt, render_mode, palette, voice, ai_provider, max_videos, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (batch_id, prompt, render_mode, palette, voice, ai_provider, max_videos, now),
            )
            for pos, brief in enumerate(briefs, start=1):
                pid = self.db.next_id("VID", "projects")
                full_brief = dict(brief, id=pid, batch_id=batch_id)
                self.db.execute(
                    """
                    INSERT INTO projects (
                        id, batch_id, position, title, status, render_mode, palette, voice, ai_provider,
                        brief_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pid,
                        batch_id,
                        pos,
                        full_brief["title"],
                        render_mode,
                        palette,
                        voice,
                        ai_provider,
                        json.dumps(full_brief, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
                created_projects.append((pid, full_brief))

        project_ids: list[str] = []
        for pid, full_brief in created_projects:
            pdir = self._project_dir(pid)
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / "brief.json").write_text(
                json.dumps(full_brief, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self._log(pid, actor, "created", f"Tạo dự án con từ {batch_id}: {full_brief['title']}")
            project_ids.append(pid)

        job_ids: list[str] = []
        if auto_run:
            for pid in project_ids:
                job = self.enqueue_run(pid, from_step="script", sync=sync, actor=actor)
                job_ids.append(job["id"])

        return {
            "batch_id": batch_id,
            "prompt": prompt,
            "project_ids": project_ids,
            "job_ids": job_ids,
        }

    def list_batches(self) -> list[dict[str, Any]]:
        rows = self.db.fetchall("SELECT * FROM batches ORDER BY rowid DESC")
        result: list[dict[str, Any]] = []
        for row in rows:
            projects = self.list_projects(batch_id=row["id"], limit=50, offset=0)
            result.append(
                {
                    "id": row["id"],
                    "prompt": row["prompt"],
                    "render_mode": row["render_mode"],
                    "palette": row["palette"],
                    "voice": row["voice"],
                    "ai_provider": row["ai_provider"],
                    "max_videos": row["max_videos"],
                    "created_at": row["created_at"],
                    "projects": projects,
                }
            )
        return result

    def list_projects(
        self,
        *,
        batch_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if batch_id:
            clauses.append("batch_id = ?")
            params.append(batch_id)
        if status:
            clauses.append("status = ?")
            params.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM projects {where} ORDER BY rowid DESC LIMIT ? OFFSET ?"
        params.extend([max(1, min(100, int(limit))), max(0, int(offset))])
        return [self._serialize_project(r) for r in self.db.fetchall(sql, tuple(params))]

    def get_project(self, project_id: str) -> dict[str, Any]:
        if not PROJECT_ID_RE.match(project_id):
            raise FactoryError("Mã dự án không hợp lệ.", status_code=400)
        row = self.db.fetchone("SELECT * FROM projects WHERE id = ?", (project_id,))
        if row is None:
            raise FactoryError(f"Không tìm thấy dự án {project_id}.", status_code=404)
        return self._serialize_project(row, include_events=True)

    def get_job(self, job_id: str) -> dict[str, Any]:
        row = self.db.fetchone("SELECT * FROM jobs WHERE id = ?", (job_id,))
        if row is None:
            raise FactoryError(f"Không tìm thấy job {job_id}.", status_code=404)
        return self._serialize_job(row)

    def update_script(
        self,
        project_id: str,
        script_data: dict[str, Any],
        *,
        actor: str = "user",
    ) -> dict[str, Any]:
        if not PROJECT_ID_RE.match(project_id):
            raise FactoryError("Mã dự án không hợp lệ.", status_code=400)
        lock = self._get_lock(project_id)
        if not lock.acquire(blocking=False):
            raise FactoryError("Dự án đang chạy pipeline, không thể sửa kịch bản lúc này.", status_code=409)
        try:
            row = self.db.fetchone("SELECT * FROM projects WHERE id = ?", (project_id,))
            if row is None:
                raise FactoryError(f"Không tìm thấy dự án {project_id}.", status_code=404)
            errors = validate_script(script_data)
            if errors:
                raise FactoryError("Kịch bản không hợp lệ: " + "; ".join(errors), status_code=400)
            normalized = normalize_script(script_data)
            now = _now()
            new_status = (
                "rework"
                if row["scenes_at"] or row["status"] in ("in_review", "approved", "failed", "rework")
                else "queued"
            )
            self.db.execute(
                """
                UPDATE projects
                SET script_json = ?,
                    scripted_at = ?,
                    scenes_json = NULL,
                    scenes_at = NULL,
                    voice_status = NULL,
                    voiced_at = NULL,
                    duration_s = NULL,
                    rendered_at = NULL,
                    qc_json = NULL,
                    qc_passed = NULL,
                    qc_at = NULL,
                    error_message = NULL,
                    reviewed_at = NULL,
                    reviewer = NULL,
                    review_note = NULL,
                    status = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (json.dumps(normalized, ensure_ascii=False), now, new_status, now, project_id),
            )
            pdir = self._project_dir(project_id)
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / "script.json").write_text(
                json.dumps(normalized, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self._log(project_id, actor, "script_edited", "Đã sửa kịch bản thủ công; kết quả phía sau đã hết hiệu lực.")
            return self.get_project(project_id)
        finally:
            lock.release()

    def _invalidate_from(self, project_id: str, from_step: str) -> None:
        idx = PIPELINE_STEPS.index(from_step)
        fields: list[str] = ["error_message = NULL"]
        if idx <= 0:
            fields.extend(["script_json = NULL", "scripted_at = NULL"])
        if idx <= 1:
            fields.extend(["scenes_json = NULL", "scenes_at = NULL"])
        if idx <= 2:
            fields.extend(["voice_status = NULL", "voiced_at = NULL", "duration_s = NULL"])
        if idx <= 3:
            fields.append("rendered_at = NULL")
        if idx <= 4:
            fields.extend(["qc_json = NULL", "qc_passed = NULL", "qc_at = NULL"])
        fields.extend(["reviewed_at = NULL", "reviewer = NULL", "review_note = NULL", "updated_at = ?"])
        self.db.execute(
            f"UPDATE projects SET {', '.join(fields)} WHERE id = ?",
            (_now(), project_id),
        )

    def _update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        current_step: str | None = None,
        completed_steps: list[str] | None = None,
        step_progress: dict[str, Any] | None = None,
        error_message: str | None = None,
        finished_at: str | None = None,
    ) -> None:
        updates: list[str] = []
        params: list[Any] = []
        if status is not None:
            updates.append("status = ?")
            params.append(status)
        if current_step is not None or status in ("completed", "failed"):
            updates.append("current_step = ?")
            params.append(current_step)
        if completed_steps is not None:
            updates.append("completed_steps_json = ?")
            params.append(json.dumps(completed_steps))
        if step_progress is not None:
            updates.append("step_progress_json = ?")
            params.append(json.dumps(step_progress, ensure_ascii=False))
        if error_message is not None:
            updates.append("error_message = ?")
            params.append(scrub_text(error_message))
        if finished_at is not None:
            updates.append("finished_at = ?")
            params.append(finished_at)
        if not updates:
            return
        params.append(job_id)
        self.db.execute(f"UPDATE jobs SET {', '.join(updates)} WHERE id = ?", tuple(params))

    def _execute_job(self, job_id: str, project_id: str, from_step: str, lock: threading.Lock) -> None:
        start_idx = PIPELINE_STEPS.index(from_step)
        completed = list(PIPELINE_STEPS[:start_idx])
        try:
            pdir = self._project_dir(project_id)
            pdir.mkdir(parents=True, exist_ok=True)
            self._invalidate_from(project_id, from_step)
            row = self.db.fetchone("SELECT * FROM projects WHERE id = ?", (project_id,))
            if row is None:
                raise RuntimeError(f"Không tìm thấy dự án {project_id}.")
            brief = _load_json(row["brief_json"])
            script = _load_json(row["script_json"])
            scenes = _load_json(row["scenes_json"])
            voice_meta = None
            if start_idx > 2 and row["voiced_at"]:
                voice_meta_path = pdir / "audio" / "voice_meta.json"
                if voice_meta_path.is_file():
                    voice_meta = json.loads(voice_meta_path.read_text(encoding="utf-8"))
            provider = None

            for step in PIPELINE_STEPS[start_idx:]:
                now = _now()
                self.db.execute(
                    "UPDATE projects SET status = ?, updated_at = ? WHERE id = ?",
                    (_STEP_TO_STATE[step], now, project_id),
                )
                self._update_job(
                    job_id,
                    status="running",
                    current_step=step,
                    completed_steps=completed,
                    step_progress={"done": 0, "total": 1, "label": f"Đang chạy {step}"},
                )
                self._log(project_id, "worker", "step_started", f"Bắt đầu bước {step}.")

                if step == "script":
                    provider = provider or self._provider_factory(str(brief.get("ai_provider") or "auto"))
                    script = generate_script(brief, provider)
                    (pdir / "script.json").write_text(
                        json.dumps(script, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    self.db.execute(
                        "UPDATE projects SET script_json = ?, scripted_at = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(script, ensure_ascii=False), _now(), _now(), project_id),
                    )
                elif step == "scenes":
                    if not script:
                        raise RuntimeError("Thiếu script.json trước bước scenes.")
                    if brief.get("render_mode") == "svg":
                        provider = provider or self._provider_factory(str(brief.get("ai_provider") or "auto"))
                    else:
                        provider = provider or self._provider_factory("mock")
                    scenes = build_scenes(
                        script,
                        brief,
                        provider,
                        cairo_available=bool(self._cairo_checker()),
                    )
                    (pdir / "scenes.json").write_text(
                        json.dumps(scenes, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    self.db.execute(
                        "UPDATE projects SET scenes_json = ?, scenes_at = ?, updated_at = ? WHERE id = ?",
                        (json.dumps(scenes, ensure_ascii=False), _now(), _now(), project_id),
                    )
                elif step == "voice":
                    if not script:
                        raise RuntimeError("Thiếu script.json trước bước voice.")

                    def _voice_cb(done: int, total: int, label: str) -> None:
                        self._update_job(
                            job_id,
                            step_progress={"done": done, "total": total, "label": label},
                        )

                    voice_meta = synthesize_voice(
                        script,
                        pdir / "audio",
                        str(brief.get("voice") or "silent"),
                        ffmpeg_bin=find_binary("ffmpeg", "FFMPEG_BIN", self._env),
                        ffprobe_bin=find_binary("ffprobe", "FFPROBE_BIN", self._env),
                        edge_tts_bin=find_binary("edge-tts", "EDGE_TTS_BIN", self._env),
                        progress_cb=_voice_cb,
                    )
                    self.db.execute(
                        "UPDATE projects SET voice_status = ?, voiced_at = ?, updated_at = ? WHERE id = ?",
                        (voice_meta["voice_status"], _now(), _now(), project_id),
                    )
                elif step == "render":
                    if not script or not scenes or not voice_meta:
                        raise RuntimeError("Thiếu dữ liệu script/scenes/audio trước bước render.")

                    def _render_cb(done: int, total: int, label: str) -> None:
                        self._update_job(
                            job_id,
                            step_progress={"done": done, "total": total, "label": label},
                        )

                    render_video(
                        script,
                        scenes,
                        voice_meta,
                        pdir,
                        font_path=find_vietnamese_font(self._env),
                        ffmpeg_bin=find_binary("ffmpeg", "FFMPEG_BIN", self._env),
                        progress_cb=_render_cb,
                    )
                    self.db.execute(
                        "UPDATE projects SET rendered_at = ?, updated_at = ? WHERE id = ?",
                        (_now(), _now(), project_id),
                    )
                elif step == "qc":
                    qc_row = self.db.fetchone(
                        "SELECT scenes_at, rendered_at FROM projects WHERE id = ?",
                        (project_id,),
                    )
                    if (
                        not script
                        or not voice_meta
                        or qc_row is None
                        or not qc_row["scenes_at"]
                        or not qc_row["rendered_at"]
                    ):
                        raise RuntimeError("Thiếu script/scenes/voice_meta/render hợp lệ trước bước QC.")
                    raw_qc = run_qc(
                        pdir,
                        script,
                        voice_meta,
                        ffprobe_bin=find_binary("ffprobe", "FFPROBE_BIN", self._env),
                    )
                    qc = scrub_secrets(raw_qc)
                    if qc != raw_qc:
                        (pdir / "qc.json").write_text(
                            json.dumps(qc, ensure_ascii=False, indent=2),
                            encoding="utf-8",
                        )
                    passed_flag = 1 if qc["passed"] else 0
                    final_status = "in_review" if qc["passed"] else "failed"
                    raw_err = "; ".join(str(item) for item in (qc.get("errors") or [])) or "QC không đạt."
                    err_msg = None if qc["passed"] else scrub_text(raw_err)
                    self.db.execute(
                        """
                        UPDATE projects
                        SET qc_json = ?, qc_passed = ?, duration_s = ?, qc_at = ?,
                            status = ?, error_message = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            json.dumps(qc, ensure_ascii=False),
                            passed_flag,
                            qc["duration_s"],
                            _now(),
                            final_status,
                            err_msg,
                            _now(),
                            project_id,
                        ),
                    )
                    if not qc["passed"]:
                        self._log(project_id, "worker", "step_failed", f"QC không đạt: {err_msg}")
                        self._update_job(
                            job_id,
                            status="failed",
                            current_step=None,
                            completed_steps=completed,
                            step_progress={"done": 0, "total": 1, "label": "QC không đạt"},
                            error_message=err_msg,
                            finished_at=_now(),
                        )
                        return

                completed.append(step)
                self._log(project_id, "worker", "step_done", f"Hoàn tất bước {step}.")

            self._update_job(
                job_id,
                status="completed",
                current_step=None,
                completed_steps=completed,
                step_progress={"done": len(PIPELINE_STEPS), "total": len(PIPELINE_STEPS), "label": "Hoàn tất"},
                finished_at=_now(),
            )
        except Exception as exc:
            err = scrub_text(str(exc))
            self.db.execute(
                "UPDATE projects SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (err, _now(), project_id),
            )
            self._log(project_id, "worker", "step_failed", f"Pipeline lỗi: {err}")
            self._update_job(
                job_id,
                status="failed",
                current_step=None,
                completed_steps=completed,
                step_progress={"done": len(completed), "total": len(PIPELINE_STEPS), "label": "Lỗi"},
                error_message=err,
                finished_at=_now(),
            )
        finally:
            lock.release()

    def enqueue_run(
        self,
        project_id: str,
        from_step: str = "script",
        *,
        sync: bool = False,
        actor: str = "user",
    ) -> dict[str, Any]:
        if not PROJECT_ID_RE.match(project_id):
            raise FactoryError("Mã dự án không hợp lệ.", status_code=400)
        if from_step not in PIPELINE_STEPS:
            raise FactoryError(f"from_step phải là một trong: {', '.join(PIPELINE_STEPS)}.", status_code=400)
        lock = self._get_lock(project_id)
        if not lock.acquire(blocking=False):
            raise FactoryError(f"Dự án {project_id} đang chạy job khác.", status_code=409)

        handed_off = False
        try:
            row = self.db.fetchone("SELECT id FROM projects WHERE id = ?", (project_id,))
            if row is None:
                raise FactoryError(f"Không tìm thấy dự án {project_id}.", status_code=404)
            now = _now()
            with self._id_lock:
                job_id = self.db.next_id("JOB", "jobs")
                self.db.execute(
                    """
                    INSERT INTO jobs (
                        id, project_id, from_step, status, current_step,
                        completed_steps_json, step_progress_json, attempt, started_at, created_at
                    ) VALUES (?, ?, ?, 'running', ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        job_id,
                        project_id,
                        from_step,
                        from_step,
                        json.dumps(list(PIPELINE_STEPS[: PIPELINE_STEPS.index(from_step)])),
                        json.dumps({"done": 0, "total": 1, "label": f"Khởi động từ {from_step}"}, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
            self._log(project_id, actor, "step_started", f"Kích hoạt job {job_id} từ bước {from_step}.")
            if sync:
                handed_off = True
                self._execute_job(job_id, project_id, from_step, lock)
            else:
                thread = threading.Thread(
                    target=self._execute_job,
                    args=(job_id, project_id, from_step, lock),
                    daemon=True,
                    name=f"vf-{job_id}",
                )
                thread.start()
                handed_off = True
        except BaseException:
            if not handed_off:
                lock.release()
            raise
        return self.get_job(job_id)

    def review_project(
        self,
        project_id: str,
        decision: str,
        reviewer: str,
        note: str,
        *,
        actor: str | None = None,
    ) -> dict[str, Any]:
        if not PROJECT_ID_RE.match(project_id):
            raise FactoryError("Mã dự án không hợp lệ.", status_code=400)
        clean_decision = str(decision or "").strip().lower()
        clean_reviewer = str(reviewer or "").strip()
        clean_note = str(note or "").strip()
        if clean_decision not in ("approve", "rework"):
            raise FactoryError("decision phải là 'approve' hoặc 'rework'.", status_code=400)
        if not clean_reviewer or not clean_note:
            raise FactoryError("Cổng duyệt bắt buộc nhập cả tên người duyệt và ghi chú.", status_code=400)

        lock = self._get_lock(project_id)
        if not lock.acquire(blocking=False):
            raise FactoryError("Dự án đang chạy pipeline, chưa thể duyệt.", status_code=409)
        try:
            row = self.db.fetchone("SELECT * FROM projects WHERE id = ?", (project_id,))
            if row is None:
                raise FactoryError(f"Không tìm thấy dự án {project_id}.", status_code=404)
            if clean_decision == "approve" and (row["status"] != "in_review" or row["qc_passed"] != 1):
                raise FactoryError(
                    "Chỉ duyệt được khi dự án đang ở trạng thái in_review và QC đạt.",
                    status_code=409,
                )
            new_status = "approved" if clean_decision == "approve" else "rework"
            now = _now()
            self.db.execute(
                """
                UPDATE projects
                SET status = ?, reviewer = ?, review_note = ?, reviewed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_status, clean_reviewer, clean_note, now, now, project_id),
            )
            self._log(
                project_id,
                actor or clean_reviewer,
                "reviewed",
                f"Quyết định: {clean_decision} — {clean_reviewer}: {clean_note}",
            )
            return self.get_project(project_id)
        finally:
            lock.release()

    def delete_project(self, project_id: str) -> dict[str, Any]:
        if not PROJECT_ID_RE.match(project_id):
            raise FactoryError("Mã dự án không hợp lệ.", status_code=400)
        lock = self._get_lock(project_id)
        if not lock.acquire(blocking=False):
            raise FactoryError("Dự án đang chạy pipeline, không thể xóa.", status_code=409)
        try:
            row = self.db.fetchone("SELECT id FROM projects WHERE id = ?", (project_id,))
            if row is None:
                raise FactoryError(f"Không tìm thấy dự án {project_id}.", status_code=404)
            pdir = self._project_dir(project_id)
            root = self.projects_dir.resolve()
            if pdir.is_symlink():
                pdir.unlink()
            elif pdir.exists():
                resolved_dir = pdir.resolve()
                try:
                    resolved_dir.relative_to(root)
                except ValueError as exc:
                    raise FactoryError("Từ chối xóa ngoài thư mục dự án.", status_code=403) from exc
                shutil.rmtree(resolved_dir)
            self.db.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return {"deleted": True, "project_id": project_id}
        finally:
            lock.release()

    def resolve_project_file(self, project_id: str, subpath: str) -> Path:
        if not PROJECT_ID_RE.match(project_id):
            raise FactoryError("Mã dự án không hợp lệ.", status_code=403)
        if (
            not subpath
            or "\x00" in subpath
            or subpath.startswith("/")
            or Path(subpath).is_absolute()
            or ".." in Path(subpath).parts
        ):
            raise FactoryError("Đường dẫn file không hợp lệ.", status_code=403)
        root = self.projects_dir.resolve()
        proj_root = (root / project_id).resolve()
        target = (proj_root / subpath).resolve()
        try:
            target.relative_to(proj_root)
            proj_root.relative_to(root)
        except ValueError as exc:
            raise FactoryError("Từ chối truy cập ngoài thư mục dự án.", status_code=403) from exc
        if not target.is_file():
            raise FactoryError("Không tìm thấy file.", status_code=404)
        return target

    def state_summary(self) -> dict[str, Any]:
        projects = self.list_projects(limit=100, offset=0)
        counts: dict[str, int] = {state: 0 for state in PROJECT_STATES}
        for p in projects:
            counts[p["status"]] = counts.get(p["status"], 0) + 1
        return {
            "total_projects": len(projects),
            "status_counts": counts,
            "recent_projects": [
                {"id": p["id"], "batch_id": p["batch_id"], "title": p["title"], "status": p["status"]}
                for p in projects[:10]
            ],
        }
