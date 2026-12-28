# Kịch bản Demo & Phản biện `Demo & Interview 1:1` (L3+)

## 1. Luồng Demo trực tiếp (5–7 phút)
1. **Bài toán & Sơ đồ workflow (1 phút)**: Mở `http://127.0.0.1:8090/create`, chỉ ra thanh 5 trạm tối giản + **sơ đồ workflow tương tác** 2 hàng (tự đổi nhánh `Vẽ tay tại máy` / `Hoạt hình` / `MuseAI`), bật/tắt mượt nút **`Sơ đồ flow`**.
2. **Thành phẩm thật & sửa lỗi trung thực (1.5 phút)**: Mở `http://127.0.0.1:8090/mine`, chiếu **`day31`** (*"Vì sao nước biển có màu xanh?"*, `1080×1920`, `63.37s`, đủ poster + nút `Tạo lại giọng`, `Hẹn đăng`, `Mở`, `Tải MP4`, `Xoá`). Trình bày cách phát hiện lỗi `edge-tts NoAudioReceived` qua stderr log và vá bằng **tách câu ngắn + backoff+jitter + `voice-rebuild` chỉ sửa cảnh im lặng**.
3. **Evaluation Gateway & L3a Live (1.5 phút)**:
   - Mở `GET http://127.0.0.1:8090/api/system/readiness` (owner, kill switch, pinned models, SLOs, retry decision table).
   - Mở `GET http://127.0.0.1:8090/api/system/metrics` (latency, success rate, retry count, failure taxonomy từ `data/traces/studio-traces.jsonl`).
   - Bật thử `POST /api/system/kill-switch` → chứng minh `POST /api/projects/day31/auto` trả **`HTTP 503`**, rồi tắt lại ngay.
4. **Chiều sâu 4 nhóm kiến thức AIM (1.5 phút)**:
   - Chỉ `submissions/p01..p03`, `s01..s07`, `t01..t03`, `agent/` (`A/M/O`), `workflow_rag/` (`W/H/R`), và kết quả CI xanh toàn bộ repo.

## 2. Câu hỏi phản biện L3+ thường gặp & trả lời bằng bằng chứng

1. **Vì sao không dùng Multi-agent tự do để dựng video?**
   - Theo `docs/roadmap-compliance/x2-pattern-chooser.md`, 6 bước media có thứ tự cố định và kiểm định được bằng code (`ffprobe`, `volumedetect`, `frame_is_flat`). Multi-agent tự chủ tăng token/latency/rủi ro gọi TTS & publish sai mà không tăng chất lượng video. Multi-agent chỉ dùng đúng chỗ (`M01–M03`: review song song 3 góc nhìn trên 3 worktree cô lập).
2. **Làm sao đảm bảo hệ thống không báo "thành công giả" khi AI/TTS lỗi?**
   - `volumedetect` kiểm cường độ âm thanh từng MP3 thật (`<= -65 dB` = `silent_sample`). `run_auto()` đánh dấu `silent_sample` nếu **bất kỳ** cảnh nào im lặng (không chỉ cảnh cuối), UI hiện badge vàng **`QC cảnh báo · thiếu giọng`**, hạ `Hẹn đăng` xuống nút phụ và mở nhánh sửa nhanh **`Tạo lại giọng (~25s)`**.
3. **Điều gì xảy ra khi retry gặp lỗi không thể phục hồi hoặc đăng bài trùng?**
   - `render/gateway.py:RETRY_POLICY` tách rõ `transient_tts` (retry có jitter + `RunRetryBudget` + tách câu) với `permanent_bad_input`, `missing_binary_or_segs`, `user_cancelled_or_kill_switch`, và `irreversible_external_publish` (tối đa 1 lần, cấm blind retry, bắt buộc người duyệt).
4. **Nếu kill switch file bị sửa hỏng JSON thì sao?**
   - **Fail closed**: `kill_switch_state()` trả `enabled: true, source: "file:kill_switch.json (corrupt-fail-closed)"` để dừng ngay mọi thao tác có tác dụng phụ.
5. **Làm sao kiểm chứng hệ thống RAG không bịa nguồn?**
   - `workflow_rag/rag.py` (`R01–R02`) dùng hybrid BM25 + TF-IDF cosine, cổng `min_cosine`/`min_coverage`, đặt chunk ở user turn, ưu tiên `ADR-002` thay thế `ADR-001`, và kiểm nguyên văn `<quote>`. Đạt `recall@3=1.0`, `MRR=1.0`, `faithfulness=1.0`, `citation_accuracy=1.0`, `abstention_rate=1.0` trên 18 câu (33,3% câu không có đáp án).
6. **Giới hạn hiện tại của sản phẩm là gì và ưu tiên tiếp theo?**
   - `edge-tts` miễn phí vẫn phụ thuộc endpoint Microsoft → giải pháp dài hạn là CIT Voice Studio local hoặc FPT/Vbee.
   - `mcp_server/` đang chạy trên `app/` (MVP stdlib); ưu tiên tiếp theo là adapter MCP trực tiếp cho `backend/` và RAG trích nguồn khoa học trực tiếp vào prompt kịch bản video.
