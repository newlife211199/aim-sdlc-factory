# Bảng Kanban tiến hóa qua các module AIM

Một sản phẩm lõi xuyên suốt: **bảng Kanban SDLC thật**, nơi một yêu cầu
phần mềm đi từ lúc mới tạo đến release qua các cột có cổng duyệt. Mỗi
module thêm đúng một lớp năng lực lên cùng repo và cùng bảng.

Lưu ý tên gọi: Module 5 của khóa AIM có tên checkpoint là "Mock Project",
nhưng sản phẩm trong repo này là bảng thật dùng được, không phải bản
dựng chơi.

| Module AIM | Lớp được thêm vào repo | Bằng chứng hoàn thành |
|---|---|---|
| 1. Prompt & Skill | Prompt P01 trích acceptance criteria gắn vào thẻ + Skill `request-triage` chấm điểm/định tuyến; eval prompt | Prompt chạy trên thẻ thật, JSON validate theo schema; Skill có test và ví dụ |
| 2. Tool & MCP | MCP server phơi bày thao tác bảng thật: `triage_request`, `get_request`, `move_request`, `search_standards` | Client liệt kê và gọi được tool; lỗi/timeout/idempotency có xử lý |
| 3. Agent | Agent thao tác trên bảng: điều phối thẻ qua cột, bộ nhớ theo thẻ, RAG trên chuẩn kỹ thuật/ADR, vai Planner–Reviewer–QA, trace + eval | Agent hoàn thành nhiệm vụ nhiều bước trên bảng thật, có giới hạn vòng lặp và báo cáo eval |
| 4. Workflow & RAG | Prompt chaining/routing, workflow song song + evaluator, agent harness, pipeline truy xuất chuẩn kỹ thuật/ADR kèm đo groundedness | Workflow chạy từ trigger đến kết quả có cổng duyệt; câu trả lời RAG trích nguồn kiểm chứng được |
| 5. Mock Project (tên checkpoint của khóa) | Chốt đề bài trên chính bảng thật này, bản chạy được trên máy local, video demo + case study kiến trúc và đánh đổi | Demo & interview 1:1: một thẻ thật đi từ đầu đến release, bảo vệ thiết kế trước câu hỏi phản biện |
| 6. L3+ | Chưa có nội dung checkpoint; ứng viên: nhiều bảng song song, tối ưu chi phí/độ trễ, eval hồi quy tự động | Xác định khi module mở |

## Điều cố ý không làm

- Không tự sinh kết quả build/kiểm thử/review; mọi kết quả trên bảng là
  do người ghi thật.
- Không để model tự merge, tự duyệt cổng người, hay tự chạy migration/xóa dữ liệu.
- Không mở rộng thành nền tảng quản lý nhiều project; một bảng SDLC thật,
  dữ liệu mẫu xóa được để dùng thật.
