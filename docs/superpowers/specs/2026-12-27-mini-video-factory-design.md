# Thiết kế Mini Video Factory (Open-Source Self-Hosted)

Ngày: **2026-12-27** · Nhánh thiết kế: **`feature/mini-video-factory`** (tách từ `feature/module2-mcp`, không ảnh hưởng `feature/s07-skill-lifecycle` / PR #1)

---

## 1. Mục tiêu & Phạm vi

### 1.1 Mục tiêu sản phẩm
Xây dựng **Mini Video Factory** — một dự án **open-source self-hosted** gọn nhẹ để bất kỳ ai `git clone` về máy (macOS, Linux, hoặc Docker) đều chạy được ngay:

- Người dùng nhập **1 yêu cầu tạo video** (chủ đề đơn hoặc yêu cầu loạt nhiều video).
- Hệ thống chạy qua **workflow 7 bước rõ ràng** (`Step 0` đến `Step 6`) để tách thành **1..5 dự án con độc lập** (`data/projects/VID-xxx/`).
- Mỗi dự án con xuất ra đầy đủ artifact thật: `brief.json`, `script.json`, `scenes.json`, `audio/`, `frames/`, `video.mp4` (`1080×1920`, H.264 + AAC, 30fps) và `qc.json`.
- Giữ vững các bất biến của repo: **code xác định giữ mọi cổng**, **lỗi hiện rõ (không im lặng bịa kết quả)**, **cổng duyệt người thật** (ghi tên người duyệt + ghi chú).

### 1.2 Nguồn cảm hứng & nguyên tắc viết mới
- Lấy ý tưởng luồng sản xuất video (tách bước kịch bản → dàn cảnh → giọng đọc → render → QC, provider gọi AI CLI cục bộ không bắt buộc paid API key) từ `/Volumes/DATA/Projects/video-tool-factory`.
- **Viết mới 100% mã nguồn, template, dữ liệu và cấu hình** — không sao chép code, dữ liệu hay file cấu hình từ dự án tham khảo.

### 1.3 Phạm vi thay đổi trong repo `aim-sdlc-factory`
- **Thay thế sản phẩm lõi trong `app/`:** thay bảng Kanban SDLC cũ bằng lõi **Mini Video Factory** (`db.py`, `doctor.py`, `ai_provider.py`, `pipeline/`, `video_factory.py`, `server.py`, `static/index.html`, `tests/`).
- **Nâng cấp `mcp_server/`:** chuyển 6 tool, 4 resource và 2 prompt sang domain Video Factory; giữ nguyên lớp bảo mật T03 (`permissions.py`: `allow`/`ask`/`deny` fail-closed, `scrub_secrets`, SQLite `IdempotencyStore`, `LoopGuard`).
- **Đóng gói open-source ở gốc repo:** `run.sh`, `.env.example`, `requirements-optional.txt`, `Dockerfile`, `docker-compose.yml`, `LICENSE` (MIT), cập nhật `README.md`, `CLAUDE.md`, `CHANGELOG.md` và ghi ADR mới `docs/decisions/0002-video-factory-pivot.md` khi triển khai.
- **Giữ nguyên làm snapshot lịch sử AIM (không chỉnh sửa):** `submissions/` (`p01`–`p03`, `s01`–`s07`, `t01`–`t03`), `skills/request-triage/`, `data/seed/`, `evals/`.

### 1.4 Ngoài phạm vi (YAGNI)
- Không làm hệ thống SaaS đa người dùng (auth, phân tách `user_id`, quota/billing, Postgres, Redis, Cloudflare R2).
- Không kéo các thư viện nặng như `opencv`, `numpy`, `faster-whisper`.
- Không làm 13 style hoạt hình người que.
- Không tự động đăng bài lên mạng xã hội (chỉ dừng ở cổng `approved` khi người dùng xem và duyệt).

---

## 2. Sơ đồ Workflow từng bước & Tiến trình chạy

### 2.1 Sơ đồ 1 — Luồng tổng thể từ yêu cầu đến phê duyệt

```mermaid
flowchart TD
    U["Người dùng nhập yêu cầu (Web UI / MCP Client)"] --> S0["Step 0: Decompose - Tách yêu cầu thành 1..5 dự án con (BATCH-xxx → VID-xxx)"]
    S0 --> Q["Khởi tạo thư mục data/projects/VID-xxx/ (brief.json, status: queued)"]
    Q --> S1["Step 1: Script - AI sinh kịch bản 5-6 cảnh JSON"]
    S1 --> V1{"Validate schema & số từ"}
    V1 -- "Sai (retry 0-1)" --> S1
    V1 -- "Sai sau 2 lần retry" --> F1["failed (ghi lỗi cụ thể)"]
    V1 -- "Hợp lệ" --> S2{"Step 2: Scenes - Chọn render_mode"}

    S2 -- "card (mặc định)" --> S2C["Tạo scenes.json theo bảng màu (cream / chalkboard / studio)"]
    S2 -- "svg (tùy chọn)" --> CHKSVG{"Kiểm tra CairoSVG có sẵn?"}
    CHKSVG -- "Không có" --> F2["failed (báo lệnh cài CairoSVG, không tự hạ cấp sang card)"]
    CHKSVG -- "Có" --> S2S["AI sinh SVG phẳng → Sanitize XML (chặn XXE/XSS/URL ngoài)"]
    S2S --> V2{"SVG hợp lệ & an toàn?"}
    V2 -- "Sai (retry 0-1)" --> S2S
    V2 -- "Sai sau 2 lần retry" --> F2
    V2 -- "Hợp lệ" --> S3
    S2C --> S3

    S3{"Step 3: Voice - Chọn giọng đọc"}
    S3 -- "voice = silent" --> S3C["Tạo audio im lặng bằng ffmpeg (voice_status: silent_chosen)"]
    S3 -- "edge-tts" --> S3E["Chạy edge-tts CLI cho từng cảnh"]
    S3E -- "Thành công" --> S4
    S3E -- "Lỗi / mất mạng" --> S3F["Fallback anullsrc (voice_status: silent_sample + cảnh báo UI)"]
    S3C --> S4
    S3F --> S4

    S4["Step 4: Render - Dựng video.mp4 (1080x1920, 30fps, H.264/AAC) + frames/*.png"]
    S4 -- "Lỗi render / timeout" --> F4["failed (lưu stderr đã lọc secret)"]
    S4 -- "Xong" --> S5["Step 5: QC - Đo thật bằng ffprobe & kiểm tra frame giữa cảnh"]
    S5 --> V5{"qc.passed == true?"}
    V5 -- "false" --> F5["failed (ghi qc.json kèm danh sách lỗi)"]
    V5 -- "true" --> S6["Step 6: Human Review Gate (status: in_review)"]

    S6 -- "decision: approve (kèm reviewer + note)" --> OK["approved (hoàn tất, lưu events)"]
    S6 -- "decision: rework (kèm reviewer + note)" --> RW["rework (sửa script/scenes → mất hiệu lực render/QC/approve cũ)"]
    RW -- "from_step=script" --> S1
    RW -- "from_step=scenes" --> S2
```

### 2.2 Sơ đồ 2 — Máy trạng thái dự án con (`VID-xxx`)

```mermaid
stateDiagram-v2
    [*] --> queued: decompose() tạo brief.json
    queued --> scripting: bắt đầu job (from_step=script)
    scripting --> scenes: script.json hợp lệ
    scripting --> failed: AI lỗi hoặc sai schema sau 2 retry

    scenes --> voicing: scenes.json hợp lệ (card hoặc SVG an toàn)
    scenes --> failed: thiếu CairoSVG hoặc SVG lỗi sau 2 retry

    voicing --> rendering: audio/*.mp3 sẵn sàng (edge_tts / silent_chosen / silent_sample)
    voicing --> failed: ffmpeg không tạo được track im lặng fallback

    rendering --> qc: video.mp4 và frames/*.png đã ghi
    rendering --> failed: ffmpeg hoặc CairoSVG lỗi hoặc timeout

    qc --> in_review: qc.json hợp lệ và passed = true
    qc --> failed: qc.passed = false (sai codec, độ phân giải, thiếu frame/audio)

    in_review --> approved: POST review (approve + reviewer + note)
    in_review --> rework: POST review (rework + reviewer + note)
    approved --> rework: PUT /script hoặc POST review (rework)

    rework --> scripting: POST run (from_step=script)
    rework --> scenes: POST run (from_step=scenes)
    failed --> scripting: POST run (from_step=script)
    failed --> scenes: POST run (from_step=scenes)
    failed --> voicing: POST run (from_step=voice)
    failed --> rendering: POST run (from_step=render)
    failed --> qc: POST run (from_step=qc)
```

Quy tắc mất hiệu lực dữ liệu cũ (**invalidation rule**):
- Chạy lại từ bước nào thì xóa kết quả của các bước phía sau bước đó trong `projects` và đánh dấu file cũ cần ghi đè trước khi chạy.
- `PUT /api/projects/{id}/script` luôn xóa `scenes_json`, `scenes_at`, `voice_status`, `voiced_at`, `duration_s`, `rendered_at`, `qc_json`, `qc_passed`, `qc_at`, `error_message`, `reviewed_at`, `reviewer`, `review_note` và chuyển trạng thái về `rework` (nếu dự án từng đi qua `scenes`).
- Chuyển `approved` bị khóa tuyệt đối nếu `qc.passed` không phải `true` hoặc thiếu `reviewer`/`note`.

### 2.3 Sơ đồ 3 — Trình tự thực thi & cập nhật tiến độ thời gian thực

```mermaid
sequenceDiagram
    actor Client as "UI / MCP Client"
    participant API as "HTTP Server / MCP Server"
    participant Factory as "VideoFactory + Worker Thread"
    participant AI as "AIProvider (CLI / REST / mock)"
    participant Media as "edge-tts / CairoSVG / ffmpeg / ffprobe"
    participant Store as "SQLite WAL + data/projects/"

    Client->>API: POST /api/batches (prompt, render_mode, palette, voice, ai_provider, max_videos, auto_run)
    API->>Factory: create_batch(payload)
    Factory->>AI: decompose_request(prompt, max_videos)
    AI-->>Factory: JSON danh sách 1..N video briefs
    Factory->>Store: Ghi batches, projects (status=queued), brief.json, events
    Factory-->>API: batch_id, project_ids[], job_ids[] (nếu auto_run=true)
    API-->>Client: 201 Created

    opt Chạy thủ công hoặc chạy lại từ 1 bước
        Client->>API: POST /api/projects/{id}/run (from_step)
        API->>Factory: enqueue_run(project_id, from_step)
        Factory->>Store: Kiểm tra lock project_id & tạo job (status=running)
        API-->>Client: 202 Accepted (job_id)
    end

    loop Polling tiến độ mỗi 1.5s trên Web UI
        Client->>API: GET /api/jobs/{job_id}
        API->>Store: Đọc current_step, completed_steps, step_progress, status, error
        API-->>Client: 200 OK (tiến độ thật từng bước)
    end

    Note over Factory,Store: Worker Thread chạy nền (giữ lock theo project_id)
    Factory->>AI: Step 1 - generate_script(brief) (retry tối đa 2)
    Factory->>Store: Cập nhật script.json & job progress (script done)
    Factory->>AI: Step 2 - generate_scenes(script) (nếu render_mode=svg)
    Factory->>Store: Sanitize SVG / lưu scenes.json (scenes done)
    Factory->>Media: Step 3 - edge-tts CLI hoặc ffmpeg anullsrc
    Factory->>Store: Lưu audio/*.mp3 + voice_meta.json (voice done)
    Factory->>Media: Step 4 - CairoSVG (nếu svg) + ffmpeg render MP4 & frames
    Factory->>Store: Lưu video.mp4 + frames/*.png (render done)
    Factory->>Media: Step 5 - ffprobe kiểm tra stream & thời lượng
    Factory->>Store: Lưu qc.json, status=in_review, job status=completed

    Client->>API: GET /files/{id}/video.mp4 (HTTP Range 206)
    API-->>Client: Stream video.mp4 + frames/*.png + qc.json
    Client->>API: POST /api/projects/{id}/review (approve/rework, reviewer, note)
    API->>Store: Kiểm tra qc.passed==true, cập nhật status & ghi events
    API-->>Client: 200 OK
```

### 2.4 Bảng chi tiết 7 bước workflow (Step 0 → Step 6)

| Bước | Chủ thể | Đầu vào | Đầu ra (`data/projects/VID-xxx/`) | Kiểm tra & Cổng | Khi lỗi / Retry | Tiến độ hiển thị trên UI |
|---|---|---|---|---|---|---|
| **Step 0: Decompose** | AI (`AIProvider`) + validator xác định | Prompt người dùng, `max_videos` (`1..5`), `render_mode`, `palette`, `voice`, `ai_provider` | Record `BATCH-xxx`, `1..5` record `VID-xxx`, `brief.json` | Schema mảng `1..max_videos` phần tử; `title`, `topic`, `audience`, `goal` không rỗng; cắt bỏ/từ chối vượt quá `5` | Retry AI tối đa **2 lần** kèm lỗi cụ thể; vẫn sai → trả HTTP `422` / lỗi rõ, không tạo dự án giả | `"Tách yêu cầu"` — `1/1` khi tạo xong danh sách `VID-xxx` |
| **Step 1: Script** | AI (`AIProvider`) + validator xác định | `brief.json` | `script.json` (`hook`, 5–6 `scenes`, `word_count`) | Đủ `5..6` cảnh; mỗi cảnh có `title`, `text`, `caption` không rỗng; `word_count` nằm trong khoảng `90..190` từ (mục tiêu `130..150`) | Retry AI tối đa **2 lần** kèm danh sách lỗi; quá giới hạn → `status=failed`, ghi `error` đã scrub secret | `"Kịch bản"` — `0/1 → 1/1` (kèm số lần thử `lần k/3`) |
| **Step 2: Scenes** | Code xác định (`card`) hoặc AI + Sanitizer (`svg`) | `script.json`, `render_mode`, `palette` | `scenes.json` | `card`: kiểm tra `palette` hợp lệ (`cream` / `chalkboard` / `studio`). `svg`: kiểm tra có `CairoSVG`, chặn `<!DOCTYPE`/`<!ENTITY>`, lọc theo allowlist, cấm URL ngoài/`<script>`/`<foreignObject>`/`on*` | Thiếu `CairoSVG` → `failed` ngay (0 retry, kèm lệnh cài). SVG lỗi/nguy hiểm → retry AI tối đa **2 lần**, quá giới hạn → `failed` | `"Dàn cảnh"` — `k/N` cảnh hoàn tất |
| **Step 3: Voice** | `edge-tts` CLI / `ffmpeg anullsrc` | `script.json`, `voice` | `audio/scene_01.mp3 .. scene_0N.mp3`, `audio/voice_meta.json` | Mỗi file MP3 tồn tại, dung lượng > `1000` byte, đo thời lượng thực bằng `ffprobe` | `voice == "silent"` → `silent_chosen`. `edge-tts` lỗi/mất mạng → fallback `anullsrc` và gắn cờ `silent_sample` + cảnh báo UI (không báo lỗi dừng pipeline) | `"Giọng đọc"` — `k/N` cảnh (`edge_tts` / `silent_sample` / `silent_chosen`) |
| **Step 4: Render** | `CairoSVG` (nếu `svg`) + `ffmpeg` | `script.json`, `scenes.json`, `audio/*.mp3`, font tiếng Việt | `video.mp4`, `frames/frame_01.png .. frame_0N.png` | `subprocess.run(list_args, shell=False)`, timeout `180s`/dự án; text `drawtext` đi qua file UTF-8 `textfile=`; `CairoSVG` gọi `unsafe=False`; đủ `N` frame giữa cảnh | Lỗi `ffmpeg` / `CairoSVG` / timeout → `failed`, lưu đuôi stderr đã lọc secret | `"Dựng video"` — `k/N` cảnh + bước ghép cuối |
| **Step 5: QC** | Code xác định (`ffprobe`) | `video.mp4`, `frames/*.png`, `audio/voice_meta.json` | `qc.json` | File tồn tại & > 0 byte; video codec `h264`, kích thước `1080×1920`, fps `30`, có audio stream `aac`, `duration_s > 0`, đủ `N` frame PNG hợp lệ | Bất kỳ điều kiện bắt buộc nào sai → `qc.passed = false`, `status = failed`. `silent_sample` là cảnh báo (`warnings`), không chặn kỹ thuật nhưng bắt buộc hiển thị rõ ở cổng người | `"QC kỹ thuật"` — `pass` / `fail` + cảnh báo `voice_status` |
| **Step 6: Review** | Người dùng thật (Web UI hoặc MCP `operator` có `human_approved=true`) | `video.mp4`, `frames/*.png`, `qc.json`, `script.json` | Cập nhật `projects.status` (`approved` hoặc `rework`), ghi `events` | Bắt buộc `reviewer` và `note` không rỗng; từ chối `approve` nếu `qc.passed != true` | Chọn `rework` → chuyển `rework`, người dùng sửa script/scenes và chạy lại từ `script` hoặc `scenes` | `"Chờ duyệt"` → `"Đã duyệt"` hoặc `"Cần sửa"` |

---

## 3. Kiến trúc hệ thống & Cấu trúc thư mục

### 3.1 Sơ đồ thành phần

```text
Web Browser (app/static/index.html)      MCP Client (JSON-RPC 2.0 stdio)
               │                                        │
               ▼                                        ▼
     app/server.py (stdlib HTTP)            mcp_server/server.py (T03 guards)
               │                                        │
               └──────────────┬─────────────────────────┘
                              ▼
                   app/video_factory.py
       (state machine, per-project Lock, job runner, human gate)
         │                 │                      │
         ▼                 ▼                      ▼
    app/db.py        app/doctor.py         app/ai_provider.py
  (SQLite WAL)    (tự dò tool & font)   (claude|agy|gemini|openai-compat|mock)
         │                                        │
         └────────────────────┬───────────────────┘
                              ▼
                        app/pipeline/
   decompose.py · script.py · scenes.py · voice.py · render.py · qc.py
```

### 3.2 Trách nhiệm & giao diện từng module

| Module | Trách nhiệm duy nhất | Giao diện chính / Phụ thuộc |
|---|---|---|
| `app/db.py` | Kết nối SQLite chế độ WAL, khởi tạo và migration schema (`batches`, `projects`, `jobs`, `events`) | `Database(db_path)`, helper transaction; chỉ dùng `sqlite3` stdlib |
| `app/doctor.py` | Tự chẩn đoán môi trường đa nền tảng (`python`, `ffmpeg`, `ffprobe`, font tiếng Việt, `edge-tts`, `cairosvg`, các AI provider khả dụng); **không bao giờ** trả giá trị API key | `run_doctor(env=None) -> dict` |
| `app/ai_provider.py` | Hợp đồng gọi AI thống nhất trả JSON theo schema, retry tối đa 2 lần, timeout, lọc secret | `AIProvider.generate_json(system, prompt, schema, timeout) -> dict`; 5 adapter: `claude` (`claude -p`), `agy` (`agy -p`), `gemini` (REST `urllib`), `openai-compat` (REST `urllib` cho OpenAI/OpenRouter/Ollama), `mock` (dùng cho test/CI); `resolve_provider(name)` |
| `app/pipeline/decompose.py` | Tách 1 prompt người dùng thành `1..5` video brief hợp lệ | `decompose_request(prompt, defaults, provider) -> list[dict]` |
| `app/pipeline/script.py` | Sinh & validate kịch bản 5–6 cảnh JSON (`hook`, `scenes`, `word_count`) | `generate_script(brief, provider) -> dict`, `validate_script(data) -> list[str]` |
| `app/pipeline/scenes.py` | Dựng `scenes.json` cho chế độ `card` (bảng màu xác định) hoặc `svg` (gọi AI + sanitize XML nghiêm ngặt) | `build_scenes(script, brief, provider, cairo_available) -> dict`, `sanitize_svg(svg_text) -> str` |
| `app/pipeline/voice.py` | Tạo MP3 từng cảnh qua `edge-tts` CLI hoặc fallback `ffmpeg anullsrc` gắn cờ rõ | `synthesize_voice(script, out_dir, voice) -> dict` |
| `app/pipeline/render.py` | Render `video.mp4` (`1080×1920`, 30fps, H.264/AAC) + `frames/frame_XX.png` cho `card` (`ffmpeg` `textfile=` + `.ass`/fade/progress bar) và `svg` (`CairoSVG` `unsafe=False` → PNG → `ffmpeg`) | `render_video(script, scenes, voice_meta, out_dir, font_path) -> dict` |
| `app/pipeline/qc.py` | Kiểm tra chất lượng thật bằng `ffprobe` và kiểm frame PNG | `run_qc(project_dir, script, voice_meta) -> dict` |
| `app/video_factory.py` | Lớp dịch vụ trung tâm: state machine, `threading.Lock` theo `project_id`, chạy job nền ghi tiến độ thật vào DB, invalidation khi sửa/chạy lại, cổng duyệt người | `VideoFactory(db_path, projects_dir, provider_factory=None)` |
| `app/server.py` | `ThreadingHTTPServer` thuần stdlib: REST API, HTTP `Range` (`206 Partial Content`) cho MP4, khóa chặt đường dẫn `/files/` trong `data/projects/` | `create_server(host, port, factory) -> ThreadingHTTPServer` |
| `app/static/index.html` | Giao diện web tiếng Việt 1 file tự chứa (không cần Node/npm), 3 màn (`Tạo yêu cầu`, `Dự án con / Pipeline`, `Xem & Duyệt`) + thanh **Doctor** | Tông `#fafafa` / `#ffffff` / `#e8e8e6` / `#0e5c3f`, không emoji |
| `mcp_server/` | JSON-RPC 2.0 `stdio` phơi bày 6 tool, 4 resource, 2 prompt cho Video Factory; giữ nguyên `permissions.py` (fail-closed, `scrub_secrets`, SQLite `IdempotencyStore`, `LoopGuard`) | `VideoFactoryMCPServer` trong `mcp_server/server.py`; `schemas.py`; `policies/permissions.json` |

### 3.3 File open-source ở gốc repo
- `run.sh`: tự ưu tiên `python3` tương thích (`>= 3.9`, ưu tiên `/opt/homebrew/bin/python3` nếu có trên macOS), tự nạp `.env` (nếu có, không in giá trị bí mật), hỗ trợ `./run.sh` (khởi chạy web UI mặc định cổng `8765`), `./run.sh [port]` và `./run.sh doctor`.
- `.env.example`: liệt kê biến môi trường tùy chọn (`VIDEO_FACTORY_AI_PROVIDER`, `CLAUDE_BIN`, `AGY_BIN`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `AI_API_BASE_URL`, `AI_API_KEY`, `AI_MODEL`, `EDGE_VOICE`, `FONT_PATH`, `FFMPEG_BIN`, `FFPROBE_BIN`, `EDGE_TTS_BIN`, `VIDEO_FACTORY_PORT`, `VIDEO_FACTORY_DATA_DIR`).
- `requirements-optional.txt`: `cairosvg>=2.7` và `edge-tts>=7.0` (chỉ cần khi dùng chế độ `svg` hoặc muốn cài `edge-tts` qua pip).
- `Dockerfile` & `docker-compose.yml`: base `python:3.11-slim`, cài `ffmpeg`, `fonts-noto-core`, `cairosvg`, `edge-tts`, mount volume `./data:/app/data`, đọc env từ `.env`.
- `LICENSE`: MIT.
- Tài liệu cập nhật khi triển khai: `README.md`, `CLAUDE.md`, `CHANGELOG.md`, `docs/decisions/0002-video-factory-pivot.md`.

---

## 4. Mô hình dữ liệu & Hợp đồng JSON

### 4.1 Schema SQLite (`data/video_factory.db`, chế độ WAL)

```sql
CREATE TABLE IF NOT EXISTS batches (
    id TEXT PRIMARY KEY,              -- ví dụ: BATCH-001
    prompt TEXT NOT NULL,
    render_mode TEXT NOT NULL,        -- 'card' | 'svg'
    palette TEXT NOT NULL,            -- 'cream' | 'chalkboard' | 'studio'
    voice TEXT NOT NULL,              -- tên giọng edge-tts hoặc 'silent'
    ai_provider TEXT NOT NULL,        -- 'auto' | 'claude' | 'agy' | 'gemini' | 'openai-compat' | 'mock'
    max_videos INTEGER NOT NULL,      -- 1..5
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,              -- ví dụ: VID-001
    batch_id TEXT NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,        -- thứ tự trong batch (1..N)
    title TEXT NOT NULL,
    status TEXT NOT NULL,             -- queued|scripting|scenes|voicing|rendering|qc|in_review|approved|rework|failed
    render_mode TEXT NOT NULL,
    palette TEXT NOT NULL,
    voice TEXT NOT NULL,
    ai_provider TEXT NOT NULL,
    voice_status TEXT,                -- 'edge_tts' | 'silent_chosen' | 'silent_sample' | NULL
    duration_s REAL,
    qc_passed INTEGER,                -- 0 | 1 | NULL
    reviewer TEXT,
    review_note TEXT,
    error_message TEXT,
    brief_json TEXT NOT NULL,
    script_json TEXT,
    scenes_json TEXT,
    qc_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    scripted_at TEXT,
    scenes_at TEXT,
    voiced_at TEXT,
    rendered_at TEXT,
    qc_at TEXT,
    reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,              -- ví dụ: JOB-001
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    from_step TEXT NOT NULL,          -- script|scenes|voice|render|qc
    status TEXT NOT NULL,             -- queued|running|completed|failed
    current_step TEXT,                -- script|scenes|voice|render|qc|NULL
    completed_steps_json TEXT NOT NULL,
    step_progress_json TEXT NOT NULL, -- ví dụ: {"done": 3, "total": 6, "label": "3/6 cảnh"}
    attempt INTEGER NOT NULL DEFAULT 1,
    error_message TEXT,
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    actor TEXT NOT NULL,              -- 'system' | 'worker' | 'mcp' | tên người duyệt
    event_type TEXT NOT NULL,         -- created|step_started|step_done|step_failed|script_edited|reviewed
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
```

Bảng `mcp_idempotency` vẫn do `mcp_server/permissions.py` quản lý trong cùng file SQLite (hoặc DB path được truyền vào) để giữ tính bền vững qua restart.

### 4.2 Cấu trúc thư mục dự án con

```text
data/projects/VID-001/
  ├── brief.json
  ├── script.json
  ├── scenes.json
  ├── audio/
  │   ├── scene_01.mp3
  │   ├── scene_02.mp3
  │   └── voice_meta.json
  ├── frames/
  │   ├── frame_01.png
  │   └── frame_02.png
  ├── video.mp4
  └── qc.json
```

### 4.3 Hợp đồng JSON chính

**`brief.json`**
```json
{
  "id": "VID-001",
  "batch_id": "BATCH-001",
  "title": "LLM dự đoán từ tiếp theo như thế nào?",
  "topic": "Cơ chế dự đoán token trong mô hình ngôn ngữ lớn",
  "audience": "Người mới tìm hiểu AI",
  "goal": "Hiểu nguyên lý xác suất token trong dưới 60 giây",
  "render_mode": "card",
  "palette": "cream",
  "voice": "vi-VN-NamMinhNeural",
  "ai_provider": "claude"
}
```

**`script.json`** (validate chặt: `5..6` cảnh, `word_count` `90..190`)
```json
{
  "hook": "AI không thực sự hiểu câu bạn hỏi — nó làm một việc khác.",
  "scenes": [
    {
      "index": 1,
      "title": "AI KHÔNG HIỂU NHƯ NGƯỜI",
      "text": "Khi bạn hỏi AI một câu, nó không suy nghĩ như con người mà tính xác suất từ tiếp theo.",
      "caption": "AI tính xác suất từ tiếp theo"
    }
  ],
  "word_count": 138
}
```

**`scenes.json`**
- Khi `render_mode == "card"`:
```json
{
  "render_mode": "card",
  "palette": "cream",
  "scenes": [
    {
      "index": 1,
      "title": "AI KHÔNG HIỂU NHƯ NGƯỜI",
      "caption": "AI tính xác suất từ tiếp theo",
      "accent_label": "01 / 06",
      "background": "#f6f2e8",
      "ink": "#1f1d18",
      "accent": "#0e5c3f"
    }
  ]
}
```
- Khi `render_mode == "svg"`: mỗi phần tử trong `scenes` chứa thêm trường `svg` đã qua `sanitize_svg()` (gốc `<svg viewBox="0 0 1080 1920">`).

**`qc.json`**
```json
{
  "project_id": "VID-001",
  "passed": true,
  "width": 1080,
  "height": 1920,
  "fps": 30.0,
  "video_codec": "h264",
  "audio_codec": "aac",
  "duration_s": 54.2,
  "voice_status": "edge_tts",
  "frames": [
    "frames/frame_01.png",
    "frames/frame_02.png",
    "frames/frame_03.png",
    "frames/frame_04.png",
    "frames/frame_05.png",
    "frames/frame_06.png"
  ],
  "warnings": [],
  "errors": [],
  "checked_at": "2026-12-27T06:30:00+00:00"
}
```

---

## 5. REST API, Giao diện Web & MCP Server

### 5.1 REST API (`app/server.py`)

| Method & Path | Mô tả | Mã trả về chính |
|---|---|---|
| `GET /api/health` | Kết quả `doctor.run_doctor()`: trạng thái `ffmpeg`, `ffprobe`, font, `edge-tts`, `cairosvg`, AI providers (không lộ key) | `200` |
| `GET /api/batches` | Danh sách `batches` kèm tóm tắt trạng thái các `projects` bên trong | `200` |
| `POST /api/batches` | Tạo yêu cầu cha, tách thành `1..5` dự án con `VID-xxx`; tùy chọn `auto_run: true` chạy nền ngay | `201`, `400`, `422`, `502` |
| `GET /api/projects` | Liệt kê dự án con (hỗ trợ `?batch_id=`, `?status=`, `?limit=`, `?offset=`) | `200` |
| `GET /api/projects/{id}` | Chi tiết 1 dự án con gồm `brief`, `script`, `scenes`, `qc`, `events`, `latest_job` | `200`, `404` |
| `PUT /api/projects/{id}/script` | Sửa tay kịch bản, validate schema, làm mất hiệu lực các bước sau và chuyển `rework` | `200`, `400`, `404`, `409` |
| `POST /api/projects/{id}/run` | Đẩy job nền chạy từ `from_step` (`script`/`scenes`/`voice`/`render`/`qc`); chặn nếu dự án đang có job chạy | `202`, `400`, `404`, `409` |
| `GET /api/jobs/{id}` | Tiến độ thật của job (`current_step`, `completed_steps`, `step_progress`, `status`, `error`) | `200`, `404` |
| `POST /api/projects/{id}/review` | Cổng duyệt người (`decision`: `approve`/`rework`, `reviewer`, `note`); chặn `approve` khi `qc.passed != true` | `200`, `400`, `404`, `409` |
| `DELETE /api/projects/{id}` | Xóa bản ghi và thư mục `data/projects/{id}/` (chặn nếu job đang chạy) | `200`, `404`, `409` |
| `GET /files/{project_id}/{subpath}` | Phục vụ `video.mp4`, `frames/*.png`, `qc.json` kèm **HTTP Range (`206 Partial Content`)**; khóa chặt trong `data/projects/` | `200`, `206`, `403`, `404`, `416` |

### 5.2 Giao diện Web (`app/static/index.html`)
- Thiết kế tối giản tự chứa (HTML/CSS/JS thuần, không build step): nền `#fafafa`, thẻ trắng `#ffffff`, viền `1px solid #e8e8e6`, 1 màu nhấn `#0e5c3f`, bo góc `10px`, không emoji.
- **Thanh trạng thái Doctor** gọn ở đầu trang: hiển thị chấm xanh/vàng/đỏ cho `ffmpeg`, `font`, `AI provider`, `edge-tts`, `CairoSVG`.
- **3 màn chính:**
  1. **Tạo yêu cầu:** ô nhập prompt + chọn `render_mode` (`card` / `svg`), `palette` (`cream` / `chalkboard` / `studio`), `voice`, `ai_provider` (`auto` hoặc chỉ định), `max_videos` (`1..5`), checkbox `Chạy pipeline ngay`.
  2. **Dự án con / Pipeline:** gom theo `BATCH-xxx`; mỗi thẻ `VID-xxx` có thanh tiến độ **6 bước trực quan** (`Script → Scenes → Voice → Render → QC → Review`) tô màu theo trạng thái thật (`done`, `running`, `failed`, `pending`), nút Chạy/Chạy lại/Xóa.
  3. **Xem & Duyệt:** trình phát `<video controls>` (poster là `frames/frame_01.png`), dải 6 frame giữa cảnh, bảng `qc.json` (banner cảnh báo vàng nếu `voice_status == "silent_sample"`), trình sửa `script.json` (nút Lưu & Chạy lại từ `scenes`), form **Cổng duyệt người** (`Người duyệt`, `Ghi chú`, nút `Duyệt` / `Yêu cầu sửa`), lịch sử `events`.

### 5.3 Nâng cấp MCP Server (`mcp_server/`)
Giữ nguyên giao thức JSON-RPC 2.0 `stdio` và toàn bộ cơ chế bảo mật trong `mcp_server/permissions.py` (`default_role: "reader"`, fail-closed, `scrub_secrets`, SQLite `IdempotencyStore`, `LoopGuard(max_identical=3)`).

| Tên Tool | Quyền `reader` | Quyền `operator` | Tham số bắt buộc / chính (`additionalProperties: false`) |
|---|---|---|---|
| `list_video_projects` | `allow` | `allow` | Tùy chọn: `batch_id`, `status`, `limit` (`1..50`), `offset` (`>=0`) |
| `get_video_project` | `allow` | `allow` | `project_id` |
| `create_video_batch` | `ask` | `ask` | `prompt`, `idempotency_key`; tùy chọn `render_mode`, `palette`, `voice`, `ai_provider`, `max_videos` |
| `run_video_pipeline` | `ask` | `ask` | `project_id`, `idempotency_key`; tùy chọn `from_step` |
| `review_video_project` | `deny` | `ask` | `project_id`, `decision` (`approve`/`rework`), `reviewer`, `note`, `idempotency_key` (cần `human_approved=true`) |
| `delete_video_project` | `deny` | `deny` | `project_id`, `idempotency_key` |

- **Resources:** `vf://factory/state`, `vf://factory/health`, `vf://projects/{id}`, `vf://projects/{id}/qc`.
- **Prompts:** `video-brief-decompose`, `video-qc-summary`.

---

## 6. Bảo mật, Đa nền tảng & Xử lý lỗi

### 6.1 Bảo mật bắt buộc
- **SVG Sanitizer (`app/pipeline/scenes.py`):**
  1. Từ chối ngay chuỗi chứa `<!DOCTYPE` hoặc `<!ENTITY` (chặn XXE/billion laughs) trước khi gọi `xml.etree.ElementTree.fromstring`.
  2. Chỉ cho phép allowlist thẻ vẽ phẳng: `svg`, `g`, `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, `path`, `text`, `tspan`, `defs`, `linearGradient`, `stop`.
  3. Loại bỏ hoàn toàn `<script>`, `<foreignObject>`, `<image>`, `<use>` ngoài, mọi thuộc tính bắt đầu bằng `on`, và mọi giá trị chứa `http://`, `https://`, `file://`, `javascript:`, `data:`.
  4. Gọi `cairosvg.svg2png(..., unsafe=False)`.
- **FFmpeg an toàn (`app/pipeline/render.py`):**
  - Mọi text đưa vào `drawtext` ghi ra file UTF-8 tạm rồi truyền qua `textfile=<path>` (tránh lỗi escape và filtergraph injection).
  - Luôn gọi `subprocess.run(list_args, shell=False, timeout=...)`.
- **Chặn Path Traversal (`app/server.py`, `app/video_factory.py`):**
  - Validate `project_id` theo regex `^VID-[0-9]{3,}$`.
  - Mọi đường dẫn phục vụ `/files/` phải thỏa `target.resolve(strict=True).is_relative_to(projects_root.resolve(strict=True))`.
- **Lọc bí mật (`scrub_secrets`):**
  - Quét mọi thông báo lỗi lưu vào DB, trả ra API và ghi trace MCP (tái dùng pattern trong `mcp_server/permissions.py` / tách helper dùng chung).

### 6.2 Đa nền tảng & Open-Source portability
- **Dò binary tự động (`app/doctor.py`):** kiểm tra biến môi trường ghi đè trước (`CLAUDE_BIN`, `AGY_BIN`, `FFMPEG_BIN`, `FFPROBE_BIN`, `EDGE_TTS_BIN`), sau đó `shutil.which()`, cuối cùng các thư mục chuẩn (`~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`).
- **Dò font hỗ trợ tiếng Việt:** ưu tiên `FONT_PATH`, sau đó quét danh sách font phổ biến trên Linux/macOS (`NotoSans-Regular.ttf`, `DejaVuSans.ttf`, `LiberationSans-Regular.ttf`, `/System/Library/Fonts/Supplemental/Arial Unicode.ttf`, `/System/Library/Fonts/Helvetica.ttc`).
- **Tương thích Python:** dùng `from __future__ import annotations`, tránh cú pháp riêng 3.10+ (`match/case`, `X | Y` ngoài annotation) để chạy ổn trên Python **3.9, 3.11 và 3.13**.
- **Cập nhật `.gitignore`:** giữ `__pycache__/`, `*.pyc`, `.venv/`, `.env`, `data/factory.db*`, bổ sung `data/video_factory.db*` và `data/projects/`.

### 6.3 Xử lý lỗi rõ ràng (không fail âm thầm)
- Thiếu `ffmpeg`/`ffprobe` → `doctor` báo đỏ, API chạy pipeline trả lỗi kèm lệnh cài (`brew install ffmpeg` / `apt install ffmpeg`).
- Chọn `render_mode: "svg"` khi thiếu `CairoSVG` → dừng ngay ở Step 2 kèm hướng dẫn `pip install -r requirements-optional.txt` hoặc `docker compose up`.
- AI CLI (`claude`/`agy`) chưa đăng nhập, hết lượt, timeout hoặc REST API lỗi HTTP → ghi thông báo cụ thể (đã scrub secret), chuyển `status=failed`.
- `edge-tts` lỗi/mất mạng → fallback `silent_sample` có cảnh báo vàng rõ ràng trên cả `qc.json` lẫn UI.

---

## 7. Chiến lược Kiểm thử & CI

### 7.1 `app/tests/`
- Test `doctor.py`: dò binary/font/provider, xác nhận không rò rỉ API key.
- Test `ai_provider.py`: mock subprocess/HTTP, retry tối đa 2 lần, timeout, scrub secret.
- Test `pipeline/decompose.py` & `script.py`: tách `1→1`, `1→N`, chặn vượt `max_videos=5`, validate schema & word count.
- Test `pipeline/scenes.py`: 3 palette `card`, SVG hợp lệ, SVG chứa `<!DOCTYPE>`, `<script>`, `<foreignObject>`, `onclick=`, `https://` đều bị chặn; thiếu `CairoSVG` báo lỗi rõ không downgrade.
- Test `pipeline/voice.py`: `silent_chosen`, giả lập `edge-tts` thành công và lỗi → `silent_sample`.
- Test `video_factory.py` & `server.py`: state machine đầy đủ, invalidation khi sửa script/rework, cổng người chặn `approve` khi `qc.passed != true`, lock chống chạy trùng job, path traversal `/files/`, HTTP `Range` (`206`).
- Test E2E thật (khi có `ffmpeg`/`ffprobe`): render 1 video nhỏ với `mock` AI provider + `silent` voice, kiểm `qc.json` `passed == true`, đúng `1080×1920`, H.264/AAC và đủ frame PNG.

### 7.2 `mcp_server/tests/`
- Test đủ 6 tool Video Factory (gọi đúng + `validation_error` schema chặt + `unknown_tool`), 4 resource, 2 prompt.
- Test `permissions.json`: `reader` mặc định (`allow`/`ask`/`deny`), `operator` với `human_approved=true/false`, `delete_video_project` luôn bị `deny`.
- Test `IdempotencyStore` bền qua restart server, `LoopGuard` chặn vòng lặp liên tiếp & xen kẽ `A-B-A-B`, và `scrub_secrets` không lọt token giả vào output lẫn trace JSONL.

### 7.3 CI (`.github/workflows/skill-ci.yml`)
- Cài `ffmpeg` và `fonts-noto-core` (Ubuntu `apt-get`) để test E2E render MP4 thật chạy ngay trên GitHub Actions.
- Chạy:
  - `python3 -m unittest discover -s app/tests -v`
  - `python3 -m unittest discover -s mcp_server/tests -v`
  - Toàn bộ validator & unit test độc lập của Module 1 (`submissions/s01`, `s03`–`s07`, `skills/request-triage/tests`, `submissions/p01`–`p03`).
- **Không** chạy `submissions/t01/evaluate_selection.py` trong CI vì file đó neo vào schema SDLC cũ; giữ nguyên `submissions/t01`–`t03` như snapshot lịch sử.
