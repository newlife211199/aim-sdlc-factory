# Video Factory Studio (`aim-sdlc-factory`)

**Video Factory Studio** là ứng dụng **open-source self-hosted** chạy trên macOS, Linux hoặc Docker — tái cấu trúc trực tiếp engine đầy đủ từ `video-tool-factory` (xem [ADR 0003](docs/decisions/0003-adopt-video-tool-factory-engine.md)), đi kèm bản gọn `app/` (stdlib) và `mcp_server/` bảo mật.

- **2 bộ dựng video thật có chuyển động:** **Whiteboard vẽ tay nét liền** (`t1–t11`, bút đi theo nét + tô màu vùng) và **Người que / SVG nhiều lớp cử động** (`render/stickman/`, `anim.py`, `motion.py`, kèm 70 ảnh preview `.jpg` trong `data/previews/`).
- **Audio & hậu kỳ:** giọng đọc `edge-tts` / CIT Voice Studio, nhạc nền (`data/music/`, tự thêm file MP3 của bạn — không đưa vào Git), SFX, phụ đề theo cụm ý, ảnh bìa, đa phiên bản.
- **Studio UI đầy đủ (`frontend/`):** Đề xuất & Chat ý tưởng, Tạo video (gallery style có ảnh mẫu thật, format số cảnh/thời lượng, chọn giọng/nhạc/AI provider `claude` / `agy`), Video của tôi, Lịch đăng & Caption đa nền tảng, Templates, Cài đặt.
- **Kèm theo lớp tối giản & MCP (`./run.sh mini`, `mcp_server/`):** bản stdlib tách `1..5` dự án con `VID-xxx` kèm `qc.json` `ffprobe` và cổng duyệt người thật.

---

## Quick Start (Full Studio)

```bash
./run.sh          # tự tạo .venv, cài requirements.txt, mở http://127.0.0.1:8090
./run.sh 9000     # đổi cổng
./run.sh doctor   # kiểm tra ffmpeg, ffprobe, font tiếng Việt, edge-tts, AI CLI
./run.sh mini     # chạy bản tối giản stdlib cũ trên http://127.0.0.1:8765
```

Yêu cầu trên máy: **Python 3.10+**, **ffmpeg / ffprobe**, và `claude` hoặc `agy` CLI (hoặc API key tùy chọn). Muốn có nhạc nền trong Studio, thả các file `.mp3` miễn phí bản quyền vào `data/music/`.

*(Bên dưới là tài liệu Docker & lớp tối giản `app/` / snapshot AIM.)*

**Chạy bằng Docker Compose (Full Studio cổng `8090`):**

```bash
docker compose up --build
# mở http://127.0.0.1:8090 (dữ liệu lưu bền vững tại ./data)
```

> Tuỳ chọn cài thêm `faster-whisper` (karaoke căn chữ tại máy): xem `requirements-optional.txt`.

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

## Tuân thủ AIM Roadmap (`L2c → L3a Technical Skills Roadmap v1.1`)

Theo [`docs/roadmap-compliance/README.md`](docs/roadmap-compliance/README.md) và [`docs/decisions/0002-video-factory-pivot.md`](docs/decisions/0002-video-factory-pivot.md), repo giữ trọn bằng chứng toàn bộ **33 checkpoint** (`P01–P03`, `S01/S03–S07`, `T01–T03`, `A01–A08`, `M01–M03`, `O01–O03`, `W01–W03`, `H01–H02`, `R01–R02`) cùng **4 chuẩn EX** và **L3a readiness** cho Video Factory Studio:

- `docs/roadmap-compliance/` — bảng đối chiếu đầy đủ 6 làn / 15 node, `x3-architecture.md`, `x2-pattern-chooser.md`, `x1-gateway-standard.md`, `architect-principles.md`, `l3a-readiness.md`.
- `submissions/` (`p01`–`p03`, `s01`–`s07`, `t01`–`t03`, `a01`–`a08`, `m01`–`m03`, `o01`–`o03`, `w01`–`w03`, `h01`–`h02`, `r01`–`r02`).
- `agent/`, `.claude/agents/` — lớp Agent, Multi-agent & Orchestrator (Module 3, chạy độc lập với snapshot Kanban `agent/kanban_*.py`).
- `workflow_rag/`, `data/seed/adr/` — lớp Workflow, Harness & RAG (Module 4, đã vá 7 HIGH + 12 MED theo `docs/module4-review-status.md`).
- `skills/request-triage/`, `data/seed/`, `evals/` — Skill, dữ liệu mẫu và eval Module 1.

---

## Giấy phép

Phát hành theo giấy phép [MIT](LICENSE).
