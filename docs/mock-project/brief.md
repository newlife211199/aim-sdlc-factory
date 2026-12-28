# Mock Project Brief — Video Factory Studio (`Chốt đề bài`)

## 1. Ai dùng & giải quyết việc gì?
- **Người dùng**: nhà sáng tạo nội dung ngắn / nhóm đào tạo / đội marketing cần biến một ý tưởng hoặc chủ đề khoa học thành **video dọc 9:16 (1080×1920, 30fps)** có kịch bản, hình minh hoạ vẽ tay/hoạt hình, giọng đọc tiếng Việt, nhạc nền và ảnh bìa — chạy hoàn toàn **trên máy local**, open-source, không phụ thuộc nền tảng SaaS trả phí bắt buộc.
- **Vấn đề giải quyết**: quy trình tạo video thủ công tốn 2–4 giờ mỗi video (viết kịch bản → vẽ minh hoạ → thu giọng → dựng → trộn nhạc → kiểm tra chất lượng). Video Factory Studio gom toàn bộ vào 1 giao diện 5 trạm kèm **sơ đồ workflow trực quan live**.

## 2. Vì sao chọn cách làm này (đơn giản nhất đủ dùng)?
- **Kiến trúc**: **Workflow xác định** (`Kịch bản → Phác hình → Giọng TTS → Dựng MP4 → Trộn nhạc → QC → Cổng duyệt người`) + gọi AI có giới hạn ở đúng 2 bước cần sáng tạo (`Kịch bản`, `Phác hình`), bọc trong **Harness / Evaluation Gateway** (`render/gateway.py`, `render/jobctl.py`).
- **Không dùng Multi-agent tự chủ** cho pipeline media vì thứ tự 6 bước cố định và mọi bước đều kiểm định được bằng code xác định (`ffprobe`, `frame_is_flat`, `volumedetect`).
- **Đủ cả 4 nhóm nội dung AIM trên cùng repo**:
  1. *Prompting & Skill*: `submissions/p01..p03/`, `skills/request-triage/` (`S01–S07`).
  2. *Tool Calling / MCP*: `mcp_server/` (Video Factory MCP v2.0, 6 tool strict schema, least privilege, secret scrubbing, LoopGuard) & `agent/kanban_mcp_server.py`.
  3. *Agent / Multi-agent / Orchestrator*: `agent/` (`A01–A08`, `M01–M03`, `O01–O03`).
  4. *Workflow / Harness / RAG*: `workflow_rag/` (`W01–W03`, `H01–H02`, `R01–R02`) + Video Factory Studio (`backend/`, `frontend/`, `render/`, `render/gateway.py`).

## 3. Kiểm soát độ tin cậy (`x1-gateway-standard` & `L3a`)
- **Chặn vòng lặp vô hạn**: khoá job đang chạy, `LoopGuard(max_identical=3)`, `jobctl` kill process tree, timeout cứng (`120s` TTS, `1800s` MuseAI).
- **Chống báo xanh giả**: `volumedetect` kiểm từng cảnh MP3; cảnh im lặng bật badge vàng **`Thiếu giọng`** / **`QC cảnh báo · thiếu giọng`** kèm nút sửa nhanh **`Tạo lại giọng (~25s)`**.
- **Retry có ngân sách & jitter**: `RETRY_POLICY` tách lỗi tạm thời (`edge-tts`: retry + backoff+jitter + tách câu ngắn) vs lỗi vĩnh viễn / kill switch / publish không đảo ngược (fail-fast). `RunRetryBudget` chặn bão retry cấp run.
- **Kill switch & rollback**: `VIDEO_TOOL_KILL_SWITCH=1` hoặc `POST /api/system/kill-switch` (yêu cầu `127.0.0.1` + `X-Xuong-Agent: 1`, fail-closed nếu file hỏng) chặn HTTP `503`. Rollback từng video qua lịch sử phiên bản (`versions/{vid}/restore`).
- **Observability**: JSONL trace đã lọc secret tại `data/traces/studio-traces.jsonl` (`trace_id`, `model_id`, `prompt_version`, `prompt_hash`, `duration_ms`, `retries_used`, `error_kind`) + `GET /api/system/metrics` + `GET /api/system/readiness`.

## 4. Giới hạn trung thực & hướng mở rộng
- `edge-tts` là dịch vụ miễn phí nên có lúc gặp `NoAudioReceived` (đã giảm thiểu bằng retry + jitter + tách câu ngắn + nhánh sửa nhanh, và khuyến nghị CIT Voice Studio local hoặc FPT/Vbee cho production lớn).
- `mcp_server/` hiện nối trực tiếp với `app/` (MVP stdlib); bước mở rộng tiếp theo là thêm adapter MCP nối thẳng vào `backend/` (Studio) và gắn RAG trích nguồn khoa học trực tiếp cho khâu tạo kịch bản video.
