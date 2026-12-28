# 0003 — Tái sử dụng & mở mã nguồn engine `video-tool-factory` đầy đủ

Ngày: 2026-12-27

## Quyết định

Sau khi chạy thử bản tối giản `Mini Video Factory` (chỉ có slide chữ tĩnh `drawtext` và UI 3 tab), Hoang quyết định **sao chép và tái cấu trúc trực tiếp engine đầy đủ từ chính dự án `/Volumes/DATA/Projects/video-tool-factory`** vào nhánh `feature/mini-video-factory` để đạt ngay chất lượng Studio thật:

- **Đã đưa vào:** `backend/app.py` (FastAPI + SQLite), `frontend/` (Studio UI đầy đủ tab Đề xuất / Chat ý tưởng / Tạo video / Video của tôi / Lịch đăng / Templates / Cài đặt), `render/` (2 bộ dựng: **Whiteboard vẽ tay nét liền `t1–t11`** và **Người que / SVG nhiều lớp cử động `anim.py` + `motion.py`**, nhạc nền, SFX, giọng `edge-tts`/CIT, ảnh bìa, versioning, AI provider `claude`/`agy`), `data/seed_topics.json`, 70 ảnh preview `.jpg` nhẹ, và bộ `tests/` gốc.
- **Đã loại bỏ toàn bộ dữ liệu cá nhân/nhạy cảm:** không copy DB cá nhân (`data/video_tool.db`), `data/claude_profiles.json`, profile Chrome (`data/museai_chrome/`), `data/vihoan/`, `data/backups/`, `.env`, `.venv/`, và kho nhạc nền 202 MB (`data/music/` — đưa vào `.gitignore`).
- **Đã làm sạch đường dẫn riêng:** `YOUR_FILES` đọc từ `VIDEO_TOOL_EXPORT_DIR` (mặc định `data/exports`), `PREFERRED_DIR` đọc từ `VIDEO_TOOL_CLAUDE_CONFIG_DIR` (mặc định `~/.claude`), đổi placeholder `~/.claude-account4` thành `~/.claude-work`.
- **Giữ nguyên:** `submissions/`, `skills/request-triage/`, `data/seed/`, `evals/`, `mcp_server/` và lớp stdlib `app/` (vẫn chạy được qua `./run.sh mini`).

## Hệ quả

- Yêu cầu `.venv` với `requirements.txt` (`fastapi`, `uvicorn`, `edge-tts`, `Pillow`, `numpy`, `opencv-python-headless`, `CairoSVG`).
- Bổ sung ghi đè quy tắc cũ "không tái dùng code từ project local" trong `CLAUDE.md` riêng cho bộ Studio `video-tool-factory` (mã nguồn thuộc sở hữu của Hoang).
