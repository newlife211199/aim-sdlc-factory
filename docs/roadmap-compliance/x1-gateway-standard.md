# EX · `x1` — Evaluation Gateway Standard

Mọi module trong `aim-sdlc-factory` đều cưỡng chế **6 kiểm soát độ tin cậy bằng code** (không dựa vào lời dặn suông trong prompt), kèm bằng chứng test.

## 1. Sáu kiểm soát bắt buộc

| Kiểm soát | Cơ chế cưỡng chế trong Video Factory Studio | Cơ chế cưỡng chế trong Agent / Workflow / RAG |
|---|---|---|
| **Infinite loops** | `job_id` duy nhất + kiểm `running` job trước khi tạo mới (`backend/app.py`), `LoopGuard(max_identical=3)` (`mcp_server/permissions.py`), `jobctl` kill tree khi dừng | `Budget` (`max_steps`, `max_tokens`), `MAX_SUBAGENT_DEPTH = 1` (`agent/subagents.py`), DAG không chu trình (`workflow_rag/workflows.py`) |
| **Hallucination / Drift** | `ffprobe` đo thật kích thước/thời lượng/audio, `frame_is_flat()`, `volumedetect` kiểm từng file MP3 thật (`silent_sample` bật cảnh báo vàng thay vì báo xanh giả) | `validator.py` (chặn schema poisoning), `min_cosine`/`min_coverage` + kiểm nguyên văn `<quote>` (`workflow_rag/rag.py`, `abstention_rate=1.0`) |
| **Retries** | Bảng quyết định `RETRY_POLICY` trong [`render/gateway.py`](../../render/gateway.py) — retry có giới hạn cho lỗi tạm thời, fail-fast cho lỗi vĩnh viễn / hủy / publish | `compute_backoff_delay()`, `CircuitBreaker` half-open, tách transient vs permanent fail-fast vào `DeadLetterQueue` (`workflow_rag/workflows.py`) |
| **Budget & Latency** | Timeout cứng: `edge-tts` `120s`, `ffprobe/ffmpeg` `30s`, `MuseAI` `1800s`; `SLOS` công bố tại `GET /api/system/readiness` | `GlobalBudget` (`max_total_tokens`, `max_cost_usd` kiểm trước khi submit worker), compaction @75% (`-63.3%` token) |
| **Safety & Irreversible actions** | **Kill switch** (`POST /api/system/kill-switch` / `VIDEO_TOOL_KILL_SWITCH=1` → HTTP `503`), `DELETE` chặn `409` khi job/publish đang chạy + `realpath` chống traversal, `require_local`, `mcp_server/` mặc định `reader` + `delete_video_project` bị `deny` | `HookEngine` (`deny > ask > allow`), chặn `rm -rf`/argv JSON/`DROP TABLE`/injection, `human_approved` + `idempotency_key`, `scrub_secrets()` (0 rò rỉ) |
| **Observability** | bảng `jobs` + `job_events` + stderr log chi tiết từng lần thử `edge-tts` + `qc.json` + `/api/system/readiness` + sơ đồ workflow trực quan live trên `/create` | `agent/tracing.py` JSONL (176 spans), `submissions/w03/evidence/w04-ops-trace.jsonl`, `cost-report.json` |

## 2. Bảng quyết định Retry (`render/gateway.py:RETRY_POLICY`)

| Loại lỗi (`error_kind`) | Số lần tối đa | Backoff (s) | Khi hết lượt | Nơi cưỡng chế |
|---|---|---|---|---|
| `transient_tts` | `3` | `[1.5, 3.0]` | Fallback `silent_sample` và gắn cảnh báo `QC cảnh báo · thiếu giọng` | `render/voice.py:make_voice` |
| `transient_ai_provider` | `2` | `[1.0]` | Dừng và hiện lỗi rõ ràng kèm stderr | `app/ai_provider.py` / `render/ai_provider.py` |
| `permanent_bad_input` | `1` | `[]` | Fail-fast HTTP `400` / `409` (không retry) | `backend/app.py` |
| `missing_binary_or_segs` | `1` | `[]` | Fail-fast HTTP `409` kèm hướng dẫn | `backend/app.py:post_project_voice_rebuild` |
| `user_cancelled_or_kill_switch` | `0` | `[]` | Ngừng ngay (HTTP `503` / `Cancelled`) | `render/jobctl.py` / `render/gateway.py` |
| `irreversible_external_publish` | `1` | `[]` | Dừng và báo người thật (cấm blind retry tránh đăng trùng) | `backend/app.py:publish_now` |
| *Loại lỗi chưa biết* | `1` | `[]` | Fail-fast (`fail_fast_unknown_error_class`) | `render/gateway.py:retry_decision` |
