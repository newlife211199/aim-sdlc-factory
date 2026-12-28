# EX · Architect Principles

Ánh xạ **6 nguyên tắc kiến trúc** từ `roadmap-overview` vào quyết định thực tế trong `aim-sdlc-factory`:

| # | Nguyên tắc | Áp dụng cụ thể trong repo |
|---|---|---|
| 1 | **Simplicity first** | Video Factory Studio dùng workflow xác định 1 luồng thay vì multi-agent phức tạp; UI `/create` thu gọn thành 1 ô nhập chính + 5 tab bước đơn giản + sơ đồ flow bật/tắt. |
| 2 | **Determinism around probability** | LLM chỉ sinh nội dung (kịch bản, dàn ý, nét vẽ); phần **chấm điểm** (`triage.py`), **kiểm định chất lượng** (`ffprobe`, `frame_is_flat`, `volumedetect`), **phân quyền** (`permissions.json`), **chặn retry/kill switch** (`render/gateway.py`) đều là code xác định. |
| 3 | **Evaluation-driven development** | Mọi nâng cấp đều gắn số đo: `P02` (`severity` 70%→100%), `P03` (8/8 chặn injection), `S03` (hợp đồng chặt 12.5%→100%), `R02` (18 câu `recall@3=1.0`, `faithfulness=1.0`), `test_voice_retry.py` & `test_gateway_l3a.py`. |
| 4 | **Fail closed and visibly** | Kill switch hỏng file → tự chuyển `enabled=True` (`corrupt-fail-closed`). `edge-tts` lỗi → không còn báo xanh giả `QC đạt`, mà gắn badge vàng **`QC cảnh báo · thiếu giọng`**, ghi stderr và mở nút **`Tạo lại giọng (~25s)`**. Phân quyền MCP thiếu approval → từ chối. |
| 5 | **Defence in depth** | Tách biên XML (`P01`/`P03`/`R01`), sanitizer SVG chặn XXE/XSS/URL ngoài (`app/pipeline/scenes.py`), `realpath` + `commonpath` chặn path traversal (`DELETE`, `/files/`), `require_local` trên thao tác đăng/kill switch, `scrub_secrets()` trên mọi trace. |
| 6 | **Measure the trade-off** | So sánh định lượng giữa chất lượng, chi phí, độ trễ và rủi ro (bảng bên dưới). |

## Ma trận đánh đổi (Quality · Cost · Latency · Risk)

| Quyết định | Chất lượng | Chi phí | Độ trễ | Rủi ro |
|---|---|---|---|---|
| `voice-rebuild` tái dùng cảnh đã có giọng thật (`volumedetect`) | Giữ nguyên cảnh tốt, chỉ phục hồi cảnh im lặng | Giảm số lần gọi TTS | `~15–35s` thay vì dựng lại toàn bộ `3–5 phút` | Thấp (ghi file `.revoice.mp3`/`.part` nguyên tử) |
| `edge-tts` miễn phí + retry ×3 (thay vì bắt buộc FPT/Vbee trả phí) | Tạm dùng được khi mạng ổn định; hay gặp `NoAudioReceived` với đoạn dài | `$0` | +`4.5s` nếu cả 3 lần fail | Trung bình (giảm thiểu bằng badge cảnh báo trung thực + nhánh tạo lại giọng nhanh) |
| Workflow xác định cho Video Studio (thay vì Agent tự chủ) | Ổn định, dễ lặp lại | Thấp (chỉ gọi AI ở bước kịch bản & phác hình) | Có thể dự đoán (`SLO <= 300s/video`) | Thấp (mọi bước đều kiểm định và có kill switch) |
| Hybrid BM25 + TF-IDF offline cho RAG (`R01–R02`) | `recall@3=1.0`, `MRR=1.0` trên tập ADR nội bộ | `$0` (không cần vector DB cloud) | `<50ms` | Trung bình khi kho văn bản lớn đa ngôn ngữ đồng nghĩa (cần embedding khi mở rộng) |
