# Mini Video Factory (`aim-sdlc-factory`)

**Mini Video Factory** là ứng dụng **open-source self-hosted** gọn nhẹ chạy trên macOS, Linux hoặc Docker: nhận **1 yêu cầu tạo video**, tách thành **`1..5` dự án con** (`data/projects/VID-xxx/`) và đưa qua **pipeline 7 bước** từ phân rã ý tưởng đến `video.mp4` (`1080×1920`, H.264 + AAC, 30fps), `qc.json` đo thật bằng `ffprobe`, và **cổng duyệt người thật**.

- **Lõi thuần Python stdlib** (không kéo framework nặng); `cairosvg` và `edge-tts` là phụ thuộc tùy chọn.
- **Code xác định giữ mọi cổng**: validate JSON schema kịch bản, sanitize SVG chống XXE/XSS/URL ngoài, đo QC thật bằng `ffprobe`, khóa `approved` nếu `qc.passed != true` hoặc thiếu `reviewer`/`note`.
- **Hỗ trợ nhiều AI provider**: CLI cục bộ (`claude`, `agy`), REST API (`gemini`, `openai-compat` / Ollama / OpenRouter), hoặc `mock` để kiểm thử ngoại tuyến.

---

## Quick Start (3 bước)

### 1. Clone repo và cấu hình `.env` (tùy chọn)

```bash
git clone https://github.com/newlife211199/aim-sdlc-factory.git
cd aim-sdlc-factory
cp .env.example .env
# Mở .env để chọn provider (mặc định VIDEO_FACTORY_AI_PROVIDER=auto)
```

### 2. Tự kiểm tra môi trường (`doctor`)

```bash
./run.sh doctor
```

Lệnh in JSON trạng thái `python`, `ffmpeg`, `ffprobe`, `edge_tts`, `font`, `cairosvg` và các `ai_providers` mà **không bao giờ in giá trị bí mật** (`API key`).

### 3. Khởi chạy server

**Cách A — Chạy trực tiếp trên máy:**

```bash
./run.sh          # mặc định http://127.0.0.1:8765 (đổi cổng: ./run.sh 9000)
```

**Cách B — Chạy bằng Docker Compose:**

```bash
docker compose up --build
# mở http://127.0.0.1:8765 (dữ liệu lưu bền vững tại ./data)
```

> Tuỳ chọn cho chế độ `render_mode: svg` hoặc cài `edge-tts` qua pip:
> `pip install -r requirements-optional.txt`

---

## Sơ đồ Workflow 7 bước (`Step 0..6`)

Chi tiết kiến trúc, máy trạng thái (`queued → scripting → scenes → voicing → rendering → qc → in_review → approved | rework | failed`) và quy tắc invalidation nằm tại [`docs/superpowers/specs/2026-12-27-mini-video-factory-design.md`](docs/superpowers/specs/2026-12-27-mini-video-factory-design.md).

```text
Yêu cầu người dùng (Web UI / MCP Client)
  │
  ▼
[Step 0] Decompose ──► Tách thành 1..5 dự án con data/projects/VID-xxx/ (brief.json, queued)
  │
  ▼
[Step 1] Script    ──► AI sinh 5–6 cảnh JSON ──► Validate schema & số từ (retry tối đa 2 lần → failed)
  │
  ▼
[Step 2] Scenes    ──► card (cream/chalkboard/studio) hoặc svg (cần CairoSVG + XML sanitizer)
  │
  ▼
[Step 3] Voice     ──► silent (silent_chosen) hoặc edge-tts (thiếu binary edge-tts hoặc lỗi mạng → fallback silent_sample + cảnh báo)
  │
  ▼
[Step 4] Render    ──► ffmpeg dựng video.mp4 (1080×1920, 30fps, H.264/AAC) + frames/*.png
  │
  ▼
[Step 5] QC        ──► ffprobe đo codec/kích thước/duration/audio + kiểm tra frame → qc.json
  │                    (qc.passed != true → failed; không tự làm giả kết quả)
  ▼
[Step 6] Human Review Gate (in_review)
  ├── decision: approve (kèm reviewer + note) ──► approved
  └── decision: rework  (kèm reviewer + note) ──► rework (xóa kết quả bước sau, chạy lại từ script/scenes)
```

---

## Bảng biến môi trường (`.env.example`)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `VIDEO_FACTORY_AI_PROVIDER` | `auto` | Chọn provider AI: `auto`, `claude`, `agy`, `gemini`, `openai-compat` |
| `CLAUDE_BIN` | *(trống)* | Đường dẫn tùy chỉnh tới CLI `claude` |
| `CLAUDE_MODEL` | `sonnet` | Model dùng khi gọi `claude` CLI |
| `AGY_BIN` | *(trống)* | Đường dẫn tùy chỉnh tới CLI `agy` |
| `AGY_MODEL` | *(trống)* | Model dùng khi gọi `agy` CLI |
| `GEMINI_API_KEY` | *(trống)* | API key cho Gemini REST API (không commit vào Git) |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Tên model Gemini |
| `AI_API_BASE_URL` | *(trống)* | Base URL tương thích OpenAI (OpenAI, OpenRouter, Ollama cục bộ) |
| `AI_API_KEY` | *(trống)* | Bearer token cho `AI_API_BASE_URL` (không commit vào Git) |
| `AI_MODEL` | *(trống)* | Tên model cho `openai-compat` |
| `EDGE_VOICE` | `vi-VN-NamMinhNeural` | Giọng đọc mặc định của `edge-tts` |
| `FONT_PATH` | *(trống)* | Đường dẫn file font `.ttf`/`.ttc` hỗ trợ tiếng Việt |
| `FFMPEG_BIN` | *(trống)* | Đường dẫn tùy chỉnh tới binary `ffmpeg` |
| `FFPROBE_BIN` | *(trống)* | Đường dẫn tùy chỉnh tới binary `ffprobe` |
| `EDGE_TTS_BIN` | *(trống)* | Đường dẫn tùy chỉnh tới binary `edge-tts` |
| `VIDEO_FACTORY_HOST` | `127.0.0.1` | Host lắng nghe của HTTP server (`0.0.0.0` trong Docker) |
| `VIDEO_FACTORY_PORT` | `8765` | Cổng HTTP server |
| `VIDEO_FACTORY_DATA_DIR` | `data` | Thư mục chứa `video_factory.db` và `projects/` |

---

## Kiểm thử & MCP Server

### Chạy bộ kiểm thử tự động

```bash
# Kiểm thử lõi Mini Video Factory & HTTP server
python3 -m unittest discover -s app/tests -v

# Kiểm thử MCP server (JSON-RPC 2.0 stdio, schema, permissions, scrubbing)
python3 -m unittest discover -s mcp_server/tests -v

# Kiểm thử Skill & validator Module 1 (snapshot lịch sử)
python3 -m unittest discover -s skills/request-triage/tests -v
python3 -m unittest discover -s submissions/p01/tests -v
python3 -m unittest discover -s submissions/p02/tests -v
python3 -m unittest discover -s submissions/p03/tests -v
python3 -m unittest discover -s submissions/s01/tests -v
python3 -m unittest discover -s submissions/s03/tests -v
python3 -m unittest discover -s submissions/s04/tests -v
python3 -m unittest discover -s submissions/s05/tests -v
python3 -m unittest discover -s submissions/s06/tests -v
python3 -m unittest discover -s submissions/s07/tests -v
python3 submissions/s01/validate_skill.py skills/request-triage
python3 submissions/s03/evaluate.py --all
python3 submissions/s04/evaluate.py
python3 submissions/s05/verify_runtime.py
python3 submissions/s06/verify_workflow.py
python3 submissions/s07/verify_lifecycle.py
```

### Chạy MCP Server (`stdio`, JSON-RPC 2.0)

```bash
# Mặc định role=reader (chỉ đọc)
python3 mcp_server/server.py

# Cấp quyền operator + xác nhận human_approved cho các tool ghi có idempotency_key
python3 mcp_server/server.py --role operator --human-approved --data-dir data
```

MCP server cung cấp:
- **6 tools**: `list_video_projects`, `get_video_project`, `create_video_batch`, `run_video_pipeline`, `review_video_project`, `delete_video_project` (mặc định bị `deny` trong `mcp_server/policies/permissions.json`).
- **Resources**: `vf://factory/state`, `vf://factory/health`, `vf://projects/{id}`, `vf://projects/{id}/qc`.
- **Prompts**: `video-brief-decompose`, `video-qc-summary`.

---

## Snapshot lịch sử AIM (Giữ nguyên không chỉnh sửa)

Theo [`docs/decisions/0002-video-factory-pivot.md`](docs/decisions/0002-video-factory-pivot.md), các thư mục bằng chứng AIM đã nộp trước khi chuyển sang Mini Video Factory được **giữ nguyên làm snapshot lịch sử**:

- `submissions/` (`p01`–`p03`, `s01`–`s07`, `t01`–`t03`)
- `skills/request-triage/`
- `data/seed/`
- `evals/`

---

## Giấy phép

Phát hành theo giấy phép [MIT](LICENSE).
