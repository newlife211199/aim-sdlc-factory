# render/wbstream — nét bút liền mạch (ink → color)

Chép nguyên từ https://github.com/Cuongyd196/whiteboard-video (commit f5591c8, 07/11/2026),
bản phát triển tiếp của geeklee/srt-whiteboard-animation — giấy phép MIT (xem `LICENSE`).

- `stream_render.py` = `scripts/stream_render.py` (chỉ đổi chỗ tìm `drawing-hand.png`).
- `region_renderer.py` = `scripts/render_stream_whiteboard.py` (chỉ đổi cách import `stream_render`).
- `drawing-hand.png` = `assets/drawing-hand.png` (tay cầm bút, đầu bút ở góc trên trái).

Tool dùng qua `render/stream_wb.py` (template có `engine: "stream"`), không chạy các file này
bằng dòng lệnh. Sửa thuật toán thì sửa ở `stream_wb.py` (lớp con), giữ hai file chép càng
giống bản gốc càng tốt để dễ cập nhật.
