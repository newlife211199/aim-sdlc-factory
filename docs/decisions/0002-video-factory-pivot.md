# 0002 — Chuyển sản phẩm lõi sang Mini Video Factory (Open-Source Self-Hosted)

Ngày: 2026-12-27

## Quyết định

Chuyển sản phẩm lõi của `aim-sdlc-factory` từ bảng Kanban SDLC sang **Mini Video Factory** — một ứng dụng open-source self-hosted nhận 1 yêu cầu tạo video, tách thành `1..5` dự án con `data/projects/VID-xxx/`, chạy qua pipeline 7 bước (`decompose → script → scenes → voice → render → qc → human review`), đồng thời nâng cấp `mcp_server/` và bộ test tương ứng.

- Ý tưởng luồng sản xuất video và provider AI CLI cục bộ lấy cảm hứng từ `video-tool-factory`.
- Mã nguồn, template, dữ liệu và cấu hình được **viết mới 100%**.
- Toàn bộ bằng chứng AIM đã nộp (`submissions/`, `skills/request-triage/`, `data/seed/`, `evals/`) được giữ nguyên làm snapshot lịch sử.

## Lý do

- Đầu ra cụ thể hơn (`video.mp4`, frame xem trước, `qc.json` đo bằng `ffprobe`) và minh họa rõ workflow nhiều bước, cổng validate xác định và cổng duyệt người thật.
- Tối giản để bất kỳ ai `git clone` về macOS/Linux/Docker đều chạy ngay (stdlib Python làm lõi, `cairosvg` và `edge-tts` tùy chọn).

## Hệ quả

- CI chạy `app/tests`, `mcp_server/tests` (có cài `ffmpeg` và `fonts-noto-core`) cùng các validator/test độc lập của Module 1 (`s01`, `s03`–`s07`, `p01`–`p03`, `skills/request-triage/tests`).
- `submissions/t01/evaluate_selection.py` được giữ làm snapshot lịch sử và không còn chạy trong CI vì neo vào schema SDLC cũ.
