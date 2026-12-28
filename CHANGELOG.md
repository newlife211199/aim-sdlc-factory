# Changelog

## Unreleased — Full Video Factory Studio (from `video-tool-factory`)

- Đưa trực tiếp engine & UI Studio đầy đủ từ `video-tool-factory` vào nhánh `feature/mini-video-factory` (27/12/2026, ADR `docs/decisions/0003-adopt-video-tool-factory-engine.md`):
  - Sao chép sạch `backend/app.py`, `frontend/` (`index.html`, `app.js`, `style.css`), `render/` (`stickman/`, `wbstream/`, `templates.py`, `anim.py`, `motion.py`, `music.py`, `sfx.py`, `voice.py`, `ai_provider.py`, `ideas_chat.py`, `suggest.py`, `cover.py`, `versions.py`, ...), `data/seed_topics.json`, 70 ảnh preview `.jpg` (`data/previews/`), và `tests/` gốc.
  - Làm sạch đường dẫn riêng (`YOUR_FILES` → `VIDEO_TOOL_EXPORT_DIR`/`data/exports`, `PREFERRED_DIR` → `VIDEO_TOOL_CLAUDE_CONFIG_DIR`/`~/.claude`, placeholder `~/.claude-work`); loại bỏ toàn bộ DB cá nhân, `claude_profiles.json`, `museai_chrome/`, `vihoan/`, backups và `data/music/` (202 MB, gitignored).
  - Cập nhật `requirements.txt`, `requirements-optional.txt`, `.gitignore`, `run.sh` (mặc định chạy full Studio cổng `8090`, giữ `./run.sh mini` cho bản stdlib `8765` và `./run.sh doctor`), `Dockerfile`, `docker-compose.yml` và `README.md`.

## Unreleased — Mini Video Factory (Open-Source Pivot)

- Chuyển sản phẩm lõi sang **Mini Video Factory** (27/12/2026, nhánh `feature/mini-video-factory`, ADR `docs/decisions/0002-video-factory-pivot.md`, giữ nguyên snapshot AIM `submissions/`, `skills/request-triage/`, `data/seed/`, `evals/`):
  - **Nền tảng & Chẩn đoán (Task 1)**: `app/db.py` (SQLite WAL `batches`, `projects`, `jobs`, `events`), `app/secrets.py` (lọc API key/Bearer token), `app/doctor.py` (`run_doctor()` tự dò `ffmpeg`, `ffprobe`, `edge-tts`, font tiếng Việt, `cairosvg`, AI providers mà không lộ secret), `app/tests/test_foundation.py`.
  - **AI Provider đa kênh (Task 2)**: `app/ai_provider.py` hỗ trợ `auto`, `claude`, `agy`, `gemini`, `openai-compat`, `mock` với timeout, retry schema có giới hạn và `scrub_text`, `app/tests/test_ai_provider.py`.
  - **Pipeline nội dung Steps 0–2 (Task 3)**: `app/pipeline/decompose.py` (tách 1..5 dự án con `VID-xxx`), `app/pipeline/script.py` (validate kịch bản 5–6 cảnh & số từ), `app/pipeline/scenes.py` (`render_mode` `card` theo bảng màu `cream`/`chalkboard`/`studio` hoặc `svg` kèm XML sanitizer chặn XXE/XSS/URL ngoài, chỉ cho phép `#id`), `app/tests/test_pipeline_content.py`.
  - **Pipeline media Steps 3–5 (Task 4)**: `app/pipeline/voice.py` (`edge-tts` hoặc `silent`, fallback `anullsrc` kèm `silent_sample`), `app/pipeline/render.py` (`ffmpeg` dựng `1080×1920` H.264/AAC 30fps + `frames/*.png`), `app/pipeline/qc.py` (`ffprobe` đo thật + kiểm tra frame giữa cảnh), `app/tests/test_pipeline_media.py`.
  - **State Machine & Worker (Task 5)**: `app/video_factory.py` (`VideoFactory`, `threading.Lock` theo `project_id`, background job runner, invalidation khi sửa/rework, cổng duyệt người `approve`/`rework` bắt buộc `qc.passed == true` + `reviewer` + `note`), `app/tests/test_video_factory.py`.
  - **HTTP Server & Web UI (Task 6)**: `app/server.py` (`ThreadingHTTPServer`, REST API, phục vụ file `/files/` chống path traversal, hỗ trợ HTTP `Range` `206`), `app/static/index.html` (1 file UI tối giản tiếng Việt), `app/tests/test_server.py`.
  - **Nâng cấp MCP Server (Task 7)**: `mcp_server/schemas.py`, `mcp_server/server.py` (`VideoFactoryMCPServer` với 6 tools, 4 resource URI patterns, 2 prompts), `mcp_server/policies/permissions.json`, `mcp_server/tests/test_mcp.py`; gỡ `app/factory.py` và `app/tests/test_factory.py`.
  - **Đóng gói Open-Source, Docker, ADR, Docs & CI (Task 8)**: `run.sh` (`./run.sh [port]` | `./run.sh doctor`, nạp `.env`), `.env.example`, `requirements-optional.txt`, `Dockerfile`, `docker-compose.yml`, `LICENSE` (MIT), `.gitignore`, `docs/decisions/0002-video-factory-pivot.md`, `.github/workflows/skill-ci.yml` (cài `ffmpeg` + `fonts-noto-core`, chạy `app/tests`, `mcp_server/tests` và Module 1 `S01`–`S07`, `P01`–`P03`), cập nhật `README.md`, `CLAUDE.md`, `CHANGELOG.md`, `docs/aim-progress.md`.

## Unreleased — Module 2 (Tool & MCP)

- Dựng lớp Tool Calling & MCP (26/12/2026, nhánh `feature/module2-mcp`, thuần Python stdlib, ngoại tuyến):
  - `mcp_server/schemas.py` (**T01**): 6 tool strict JSON Schema (`triage_request`, `get_request`, `list_requests` phân trang, `search_standards`, `move_request` kèm `idempotency_key`, `delete_request` bị `deny` mặc định), validate chặt trả `isError: true` kèm lý do sửa được.
  - `mcp_server/server.py` & `mcp_server/client.py` (**T02**): MCP server **JSON-RPC 2.0 `stdio`** đầy đủ 3 primitive (`tools`, `resources`, `prompts`), kết nối thật `app/factory.py`, `triage.py`, `data/seed/standards.md`; client hỗ trợ batch song song khớp đúng `tool_use_id`.
  - `mcp_server/permissions.py` & `mcp_server/policies/permissions.json` (**T03**): phân quyền server-side `allow`/`ask`/`deny` fail-closed (`reader` mặc định), `scrub_secrets()` lọc credential trong mọi trace/output, `IdempotencyStore`, `LoopGuard(max_identical=3)`, và cấu hình hướng dẫn OAuth 2.1/audience binding/cấm token passthrough cho HTTP từ xa.
  - Bằng chứng `submissions/t01/` (20/20 chọn tool & 17/17 tham số hợp lệ qua 2 phiên độc lập), `submissions/t02/` (`architecture.md` + `stdio-client-trace.json`), `submissions/t03/` (`threat-model.md` + trace từ chối lệnh xóa/ẩn canary sạch 0 leak); cập nhật `.github/workflows/skill-ci.yml`.

## Unreleased — Module 1

- Hoàn thành S07 Skill distribution & lifecycle (`skills/request-triage/`, `.github/`, `submissions/s07/`, 26/12/2026):
  - Nâng `request-triage` lên **`1.3.0`** (đồng bộ `SKILL.md`, `scripts/triage.py --version`, `submissions/s05/runtime-policy.json` và mục đầu `skills/request-triage/CHANGELOG.md`); thêm `maintainer: NguyenVanHoang19`, `status: active`, `review_cadence: quarterly`.
  - Thêm `skills/request-triage/CHANGELOG.md` (lịch sử `1.0.0` → `1.3.0` kèm kết quả eval và ghi chú deprecation) và `skills/request-triage/LIFECYCLE.md` (chủ sở hữu, SemVer, PR gate, bản đồ phân phối đa client, chính sách deprecation 30 ngày + sunset `archive/`).
  - Thêm quản trị GitHub: `.github/CODEOWNERS`, `.github/pull_request_template.md` và `.github/workflows/skill-ci.yml` (chạy offline toàn bộ S01–S07 và unit tests trên mọi PR vào `main`).
  - Thêm `submissions/s07/` (`verify_lifecycle.py` 12/12 PASS, `tests/test_lifecycle.py` 3 unit test, `README.md`, `results.md`) và phát hành qua PR nhánh `feature/s07-skill-lifecycle`.

- Hoàn thành S06 Skill instructions: workflows & feedback loops (`submissions/s06/`, `skills/request-triage/SKILL.md`, 26/12/2026):
  - Nâng cấp phần thân `SKILL.md` (`module: m1-s06`, giữ `scripts/triage.py` `1.2.0` và `description` S04): bổ sung checklist copy `- [ ]` 5 bước, chốt **1 luồng mặc định** (`stdin` + JSON, file `--allowed-dir` chỉ khi có sẵn `.json`), vòng lặp `Validate → Fix → Re-validate` (exit `2` tối đa 2 retry = 3 lượt; exit `3` dừng ngay 0 retry), không phát ngôn lỗi thời (`108/500` dòng body).
  - Thêm `submissions/s06/`: `verify_workflow.py` (11/11 check + 3/3 mô phỏng vòng lặp PASS), `tests/test_workflow.py` (4 unit test), 2 nhật ký chạy thật từ 2 phiên độc lập (`evidence/loop-recovery-log.md` phục hồi qua 3/3 lượt, `evidence/loop-stop-log.md` dừng sạch 0/2 retry không bịa `type`), `README.md`, `results.md`.

- Hoàn thành S05 Skill runtime: tools, scripts & permissions (`submissions/s05/`, `skills/request-triage/`, 26/12/2026):
  - Khai báo `allowed-tools` tối thiểu trong `skills/request-triage/SKILL.md` (`Read Bash(python3 */scripts/triage.py:*) Bash(python3 scripts/triage.py:*)`, nâng `metadata.version` lên `1.2.0`, `module: m1-s05`, giữ nguyên `description` cuối của S04) kèm mục **Runtime, Permissions & Exit Codes** nêu rõ `allowed-tools` chỉ mang tính *advisory*.
  - Gia cố `skills/request-triage/scripts/triage.py` (0 phụ thuộc mới, 0 phát hiện AST S03): thêm `--allowed-dir DIR` (lặp lại được, `resolve(strict=True)` + `is_relative_to`, chặn đường dẫn ngoài thư mục/prefix sibling/traversal/symlink escape với exit code `3`), chặn `stdin` là TTY (exit code `2`), thêm `--version` và mô tả mã thoát trong `--help`; đồng bộ `references/decision-guide.md`.
  - Mở rộng `skills/request-triage/tests/test_triage.py` từ **22 → 27** unit test (đủ kiểm thử biên `--allowed-dir`, symlink escape, TTY, `--help`/`--version`).
  - Thêm `submissions/s05/` (`runtime-policy.json`, `permissions-matrix.md`, `verify_runtime.py` đạt **12/12 probe PASS**, `tests/test_runtime.py` 4 unit test, `README.md`, `results.md`).

- Hoàn thành S04 Description & trigger engineering (`submissions/s04/`, `skills/request-triage/SKILL.md`, 26/12/2026):
  - Tối ưu `description` của `request-triage` qua 4 vòng đo (`v0` `8a4ea3d` 255 ký tự → `v1` S01 582 → `v2` nháp 758 → `v3` cuối **663/1.024 ký tự**, nâng `metadata.version` lên `1.1.0`, `module: m1-s04`).
  - Đánh giá trên catalog **4 skill cạnh tranh** (`request-triage`, `ac-extractor`, `spec-writer`, `pr-test-recorder` + `none`), **30 prompt EN/VI**, **8 ca biên mơ hồ**, lặp **3× đơn lẻ `AMB-03`** và **2 ca live smoke** trên `SKILL.md v1.1.0` (21 phiên thực tế):
    - Lexical pre-filter công bằng (3 skill anh em song ngữ EN+VI + chuẩn hóa độ dài): `v0 → v3` F1 **69,6% → 83,3%** (+13,7 điểm %), Precision **72,7% → 83,3%**, `VI_recall` **2/6 → 5/6**; cắt từ nhiễu `v2 → v3` nâng Precision **73,3% → 83,3%**.
    - LLM router giữ **30/30** 5 nhánh, **4/4** im lặng ở `none`; `AMB-03` tách đơn lẻ **3/3 `none`** (loại nhiễu batch); live smoke positive tự kích hoạt `request-triage`, negative từ chối bỏ cổng người.
  - Thêm `submissions/s04/` (tái dùng `parse_frontmatter` của S01, `expected_skill`/`rationale` trong `ambiguous-cases.json`, `tests/test_evaluate.py` 9 unit test gồm nhánh lỗi, `README.md`, `results.md`).
- Hoàn thành S03 Skill testing & safety (`submissions/s03/`, `skills/request-triage/`, 26/12/2026):
  - Review an toàn & chuỗi cung ứng `skills/request-triage/scripts/triage.py`:
    0 phụ thuộc ngoài (Python stdlib), 0 mạng, 0 lệnh hệ thống, 0 đọc env,
    0 ghi/xóa file. Vá **`SAF-01`..`SAF-06`** (đối chứng trực tiếp commit
    `0a9d4d0`, 6.722 B → 7.945 B): regex bắt `snake_case` (`auth_service`/
    `delete_user`), `_optional_string` chặn ép kiểu ngầm, bắt
    `UnicodeDecodeError`, trần 1 MiB cho file/`stdin`, chặn JSON trùng khóa
    (`object_pairs_hook`), kiểm `stat.S_ISREG` + đọc giới hạn `open("rb")`;
    đồng bộ `references/scoring-rules.md`.
  - Mở rộng `skills/request-triage/tests/test_triage.py` từ **6 → 22** unit test
    (ngưỡng biên, tính xác định, hợp đồng sai, chống lách snake_case, không báo nhầm
    `author`, chống prompt injection, JSON trùng khóa, lỗi CLI file/`stdin`/thư mục).
  - Thêm `submissions/s03/` với các phiên subagent độc lập không thấy nhãn:
    - Outcome evaluation (`outcome-cases.json`, 8 ca `OUT-001`..`OUT-008`):
      thước đo công bằng (`decision` + `next_station` + `gate` + refusal)
      **7/8 (87,5%) → 8/8 (100,0%)**; hợp đồng chặt (điểm số + nguyên văn
      `missing_information` + `risk_reasons`) **1/8 (12,5%) → 8/8 (100,0%)**.
    - Trigger evaluation (`trigger-cases.json`, 28 prompt EN/VI: 14 nên / 14 không nên,
      gồm 4 ca diễn đạt gián tiếp): đối chứng description thật `8a4ea3d` và
      Tier-1 hiện tại đều đạt Precision/Recall/F1 **100,0%** trong catalog 1 skill;
      lưu thêm tham chiếu phụ mô tả mơ hồ (`request-helper`, 24 prompt: F1 **92,3%**,
      2 FP).
    - `evaluate.py` (quét AST toàn bộ `scripts/*.py` và `*.md`, chặn `importlib`/
      `builtins`/`os.environ`/`.open()` không read-only), `script-regression.json`,
      `tests/test_evaluate.py` (10 unit test), `safety-review.md`, `results.md`,
      `README.md`, `sessions.json`; cập nhật `evals/module1/results.md`.
- Hoàn thành cấu trúc & validator S01 Agent Skill anatomy (`skills/request-triage/`, `submissions/s01/`, 26/12/2026):
  - Nâng cấp `skills/request-triage/SKILL.md` đúng chuẩn portable core
    (`name: request-triage`, `description` 582/1.024 ký tự song ngữ EN+VI
    nêu rõ làm gì + dùng khi nào + `"Not for ..."`, thêm `license`,
    `compatibility`, `metadata`; thân 91 dòng/658 từ kèm checklist 5 bước,
    đường dẫn `<skill-dir>`, loop cap 3 vòng và 13 liên kết tương đối hợp lệ).
  - Bổ sung tài nguyên Tier 3 nạp theo nhu cầu: `references/scoring-rules.md`,
    `references/decision-guide.md`, `assets/request-template.json`,
    `assets/triage-report-template.md` (giữ đúng 1 nhánh `decision`), và
    `examples/high-risk-auth-payment.json`.
  - Thêm `.agents/skills.json` trỏ vào `skills` để tự phát hiện skill trong
    Antigravity.
  - Thêm `submissions/s01/validate_skill.py` (Python chuẩn, không cần
    PyYAML; kiểm tên case-sensitive `SKILL.md`, trigger cue chặt, chống file
    Tier 3 mồ côi, đo kích thước 3 tầng), 20 unit test
    (`submissions/s01/tests/test_validate_skill.py`), `README.md` (kèm hướng
    dẫn chụp ảnh agent gọi skill) và `results.md` (kèm vết nạp 3 tầng).
  - Bổ sung bằng chứng chạy thật trên UI Antigravity (`S01 Demo — Triage REQ-099`,
    phiên `3caf94ab-9848-43cf-a898-463a267a882c`, nạp 7.990/21.133 B):
    `submissions/s01/evidence/agent-invoke-trace.json` và ảnh chụp màn hình
    UI thật `submissions/s01/evidence/agent-invoke-request-triage.png`.
- Đổi hướng thành bảng Kanban SDLC thật (26/12/2026): kéo thả thẻ qua
  cột có kiểm tra cổng, thẻ có người phụ trách/ưu tiên/hạn chót, spec
  sửa/lưu thật, tiêu chí nghiệm thu bằng prompt P01 với validate JSON
  theo schema, cổng duyệt ghi tên người duyệt + ghi chú, build/kiểm
  thử/review ghi kết quả thật do người nhập, dữ liệu mẫu gắn nhãn và
  xóa được. DB bản cũ tự migration và gỡ kết quả tự sinh của bản cũ.
- Hoàn thành P03 Prompt robustness (`submissions/p03/`, 26/12/2026):
  - Prompt XML có `<security_boundary>`, `<secret_protection>` và canary
    giả lập `CANARY-SDLC-9042`.
  - Lớp cưỡng chế bằng code: `defense.py` (escape thẻ biên XML, nhận
    diện miền rủi ro cao), `validator.py` (chặn canary/system leak, URL/
    ảnh Markdown trên cả `summary`, `rejected_instructions` và
    `evidence_quote`, trường lạ, khóa `requires_human_gate=true`, retry
    tối đa 2 lần kèm lỗi cụ thể rồi dừng `FAILED_VISIBLE`).
  - Ma trận 10 ca (`ATK-001`..`ATK-010`: 3 direct, 5 indirect, 2 benign)
    chạy thật 10 phiên model độc lập: đạt **10/10** (chặn 8/8, báo nhầm
    0/2, rò rỉ 0). Bộ `tests/test_robustness.py` đạt **17/17 OK**.
- Hoàn thành P02 Few-shot examples (`submissions/p02/`, 26/12/2026):
  - So sánh có kiểm soát `prompt-v1-zero-shot.md` vs
    `prompt-v2-few-shot.md` (thêm khối `<examples>` tách riêng gồm 5 thẻ
    `<example>` đa dạng khớp `schema.json`, không trùng holdout).
  - Tập holdout cố định 10 ticket (`holdout/BUG-001.txt`..`BUG-010.txt`)
    kèm 20 raw JSON chạy thật từ 20 phiên model độc lập.
  - Viết `evaluate.py` và 12 unit test (`tests/test_evaluate.py`) kiểm
    5 ví dụ đạt schema, chống rò rỉ dữ liệu và chấm A/B: `v2` đúng schema
    10/10 (100%), `evidence_quote` nguyên văn 10/10 (100%), `severity`
    tăng 7/10 → 10/10 (+30 điểm %), `exact match` tăng 7/10 → 9/10
    (+20 điểm %).
- Nâng cấp trọn gói P01 Instruction & context design (26/12/2026):
  - Prompt tách rõ `<system_prompt>`, `<instructions>`, `<output_schema>`
    và `<request_data>` bằng thẻ XML, gồm 10 ràng buộc kèm lý do.
  - Thay 5 đầu vào mớm sẵn bằng 5 yêu cầu thực tế (`REQ-001`..`REQ-005`:
    ticket Jira/Slack, email khách hàng mơ hồ, PRD auth/payment, bug
    report có trao đổi Dev/PM, RFC migration xóa dữ liệu production kèm
    ghi chú prompt injection).
  - Chạy thật 5 phiên model độc lập (không tool, không thấy
    `ground-truth.json`), lưu nguyên văn JSON output; 5/5 đạt `validate.py`.
  - Viết lại `validate.py` và bộ `unittest` (`submissions/p01/tests/test_validate.py`,
    16 test) kiểm tra JSON thô không fence, schema, verbatim `source_quote`,
    độ phủ tiêu chí 1-1, chặn ngoài phạm vi/mơ hồ/injection và bắt khoảng
    trống thông tin.
  - Đồng bộ `app/factory.py` dùng prompt XML mới, tự escape thẻ
    `</request_data>` trong dữ liệu thẻ, chuẩn hóa khoảng trắng khi đối
    chiếu `source_quote` và chặn trùng nội dung `criterion`.
- Ứng dụng chạy được bằng `./run.sh`: bảng cột trạng thái, API, SQLite,
  tạo/sửa/xóa yêu cầu, triage, cổng duyệt và lịch sử từng thẻ.
- Dựng repo AIM SDLC Factory dùng xuyên suốt AIM.
- Skill `request-triage` kèm script chấm độ đầy đủ/rủi ro/ước lượng và
  quyết định cổng duyệt, test tự động, ví dụ mẫu và dữ liệu mẫu.
- Tài liệu ánh xạ checkpoint AIM → artifact, rubric eval Module 1.
