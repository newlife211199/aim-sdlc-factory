# L3a Specialist — Production Readiness & Runbook (Video Factory Studio)

Tài liệu chứng nhận sẵn sàng vận hành (`L3a specialist` + `W03` exit gate) cho **Video Factory Studio** chạy local/self-hosted tại `http://127.0.0.1:8090`.

## 1. Hồ sơ vận hành

| Hạng mục | Giá trị |
|---|---|
| **Owner** | `newlife211199` (ghi đè qua env `VIDEO_TOOL_OWNER`) |
| **Runtime** | FastAPI + Uvicorn + SQLite + ffmpeg/ffprobe + Python 3.13 (`.venv`) |
| **Readiness endpoint** | `GET /api/system/readiness` |
| **Kill switch endpoint** | `POST /api/system/kill-switch` (`{"enabled": true, "reason": "..."}`) — chỉ local (`require_local`) |
| **Kill switch env / file** | `VIDEO_TOOL_KILL_SWITCH=1` hoặc `data/kill_switch.json` (tự tạo khi bật, fail-closed nếu file hỏng) |
| **Pinned models** | `script_model: "sonnet"`, `museai_model: "sonnet"`, `edge_tts_default: "vi-VN-NamMinhNeural"`, `video_spec: "1080x1920@30fps H.264/yuv420p AAC 44.1kHz stereo"` |
| **SLOs** | Dựng 6 cảnh local p95 `<= 300s` · `voice-rebuild` p95 `<= 60s` · Remix nhạc p95 `<= 20s` · QC đúng `1080×1920` và `<= 1` cảnh phẳng · MuseAI timeout cứng `1800s` · TTS timeout cứng `120s` |

## 2. Runbook xử lý sự cố nhanh

### Tình huống A — Khẩn cấp tạm dừng toàn bộ job dựng / tạo giọng / đăng bài
```bash
# Cách 1: API local (có hiệu lực tức thì, không cần restart)
curl -X POST http://127.0.0.1:8090/api/system/kill-switch \
  -H 'Content-Type: application/json' \
  -H 'X-Xuong-Agent: 1' \
  -d '{"enabled": true, "reason": "Investigating TTS/render issue"}'

# Cách 2: Biến môi trường khi khởi động lại
VIDEO_TOOL_KILL_SWITCH=1 ./run.sh 8090
```
Mọi request mới tới `POST /api/projects/{pid}/auto`, `POST /api/projects/{pid}/voice-rebuild`, `POST /api/projects/{pid}/publish` sẽ lập tức trả **HTTP `503`**; `GET /api/system/readiness` trả `ok: false, status: "halted_by_kill_switch"`. Mở lại bằng `{"enabled": false, "reason": "Resolved"}`.

### Tình huống B — Video báo `QC cảnh báo · thiếu giọng` (`silent_sample`)
1. Xem stderr server log tìm dòng `[voice] edge-tts attempt .../3 failed`.
2. Nếu là lỗi tạm thời Microsoft `NoAudioReceived` / mạng chập chờn → bấm **`Tạo lại giọng`** trên `/mine` hoặc **`Tạo lại giọng (~25s)`** trên màn QC (`/create`). Hệ thống giữ nguyên các cảnh đã có giọng thật và chỉ tạo lại cảnh im lặng.
3. Nếu lỗi kéo dài → đổi sang giọng CIT Voice Studio local hoặc tách ngắn câu đọc trong dàn ý.

### Tình huống C — Rollback
- **Rollback từng video**: `POST /api/projects/{pid}/versions/{vid}/restore` (hoặc bấm `Dùng lại bản này` trong mục *Các bản video cũ* ở Trạm 04).
- **Rollback mã nguồn**: `git revert <commit> && ./run.sh 8090` (mọi commit đều qua `unittest` + `node --check`).

## 3. Checklist Security Review
- [x] Không commit `.env`, `data/video_tool.db`, `data/claude_profiles.json`, `data/museai_chrome/`, `data/projects/`, `data/music/`.
- [x] `require_local(request)` bảo vệ `publish_now`, `publish_open`, `toggle_kill_switch`.
- [x] `DELETE /api/projects/{pid}` kiểm `os.path.realpath` + `commonpath` chặn path traversal và từ chối `409` khi job/publish đang chạy.
- [x] `kill_switch_state` fail-closed khi file `kill_switch.json` hỏng JSON.
- [x] `mcp_server/` mặc định `role=reader`, `delete_video_project` bị `deny` cứng, mọi trace qua `scrub_secrets()`.
- [x] SVG scene sanitizer chặn XXE/XSS/URL ngoài (`app/pipeline/scenes.py`).

## 4. Kịch bản Demo 1:1
1. Mở `http://127.0.0.1:8090/create`, xem sơ đồ workflow 2 hàng + toggle **`Sơ đồ flow`**.
2. Kiểm tra `GET /api/system/readiness` thấy đủ `owner`, `kill_switch`, `pinned_models`, `slos`, `retry_policy`, `rollback`.
3. Mở video `day31` từ `/mine` — chỉ ra poster `frame1.jpg`, badge trung thực `Thiếu giọng`, nhánh sửa nhanh `Giọng TTS → Dựng MP4 → QC`, nút `Tải MP4` và `Xoá`.
4. Trình diễn bật/tắt kill switch qua API (trả `503` khi bật, khôi phục ngay sau đó).
5. Chỉ sang bộ test tự động toàn repo (`tests/`, `app/tests/`, `mcp_server/tests/`, `agent/tests/`, `submissions/m01/tests/`, `workflow_rag/tests/`).
