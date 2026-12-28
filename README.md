# AIM SDLC Factory — Bảng Kanban SDLC thật

Một **bảng Kanban quản lý yêu cầu phần mềm dùng thật**, đồng thời là repo
duy nhất đi xuyên suốt lộ trình AIM: mỗi module bổ sung một lớp năng lực
lên cùng bảng này, không đổi domain, không viết lại từ đầu.

```text
Mới / Thiếu thông tin → Viết spec → Chờ duyệt spec → Đang làm
  → Kiểm thử → Review → Chờ release → Đã release
```

Repo dựng mới hoàn toàn, không dùng code/dữ liệu/cấu hình của project
nào đã làm trước đây. Không gọi API trả phí, chạy ngoại tuyến: chấm điểm
triage và kiểm tra cổng là code xác định, trạng thái lưu trong SQLite.

## Bảng làm được gì

- **Kéo thả thẻ** giữa các cột; backend kiểm tra điều kiện cổng, kéo sai
  thì báo lỗi rõ lý do và thẻ ở nguyên cột cũ. Không nhảy cóc qua cổng.
- **Thẻ yêu cầu thật**: tạo/sửa/xóa, người phụ trách, ưu tiên, hạn chót,
  tìm kiếm và lọc theo loại/người phụ trách/ưu tiên, lịch sử thay đổi
  từng thẻ ghi thật.
- **Triage thật** bằng Skill `request-triage`: độ đầy đủ, rủi ro, ước
  lượng, định tuyến và quyết định cổng người/tự động.
- **Spec thật**: trường spec sửa và lưu được; nút tạo bản nháp ghép từ
  dữ liệu thẻ để người phụ trách sửa, hệ thống không bịa nội dung ngoài thẻ.
- **Tiêu chí nghiệm thu bằng prompt P01**: sao chép prompt đã điền dữ
  liệu thẻ, đưa cho model, dán JSON output vào; backend validate theo
  schema P01 (đủ trường, không thừa trường, mã `AC-n`, `source_quote`
  có nguyên văn trong dữ liệu thẻ) rồi mới lưu. JSON sai báo lỗi từng
  mục và không lưu.
- **Cổng duyệt thật**: duyệt/trả lại kèm tên người duyệt và ghi chú, lưu
  vào lịch sử. Yêu cầu rủi ro cao bắt buộc qua cổng duyệt spec.
- **Build/Kiểm thử/Review ghi kết quả thật do người nhập**: build ghi
  nhánh/link PR; kiểm thử ghi đạt/không đạt kèm ghi chú/link bằng chứng;
  review ghi quyết định và người review. Hệ thống không tự sinh kết quả
  thành công. Kiểm thử không đạt hoặc review yêu cầu sửa thì thẻ quay
  về cột Đang làm. Chỉ release được khi kiểm thử đạt, review duyệt và
  (nếu rủi ro cao) đã qua cổng duyệt spec, kèm người duyệt release.

Lần chạy đầu bảng có 6 thẻ **dữ liệu mẫu** (gắn nhãn rõ trên thẻ) để mở
lên xem. Bấm **Xóa dữ liệu mẫu** để bắt đầu bảng trống dùng thật; thẻ tự
tạo không bị ảnh hưởng. **Nạp lại dữ liệu mẫu** đưa 6 thẻ mẫu trở lại mà
vẫn giữ thẻ thật.

## Chạy ứng dụng

```bash
./run.sh
# rồi mở http://127.0.0.1:8765
```

Đổi cổng nếu cần: `./run.sh 9000`. Yêu cầu: Python 3.10+, không cần cài
thêm thư viện, không cần mạng. Dữ liệu lưu tại `data/factory.db` (tự tạo
khi chạy lần đầu, không đưa vào Git). DB của bản cũ mở được: ứng dụng tự
thêm cột mới và gỡ kết quả build/kiểm thử/review tự sinh của bản cũ để
bảng chỉ còn ghi kết quả thật.

## Cách dùng một thẻ từ đầu đến release

1. Tạo yêu cầu; triage tự chấm và đặt thẻ ở cột Mới / Thiếu thông tin
   hoặc Viết spec.
2. Bổ sung tiêu chí nghiệm thu bằng tay hoặc bằng prompt P01 trong chi
   tiết thẻ.
3. Tạo bản nháp spec, sửa, lưu. Rủi ro thấp kéo thẳng sang Đang làm;
   rủi ro cao qua cột Chờ duyệt spec và cần người duyệt ghi tên + ghi chú.
4. Làm xong ghi nhánh/link PR thật, kéo sang Kiểm thử, ghi kết quả thật.
5. Kiểm thử đạt thì sang Review, ghi quyết định của người review.
6. Review duyệt thì sang Chờ release; người duyệt release ghi tên + ghi
   chú để thẻ vào Đã release.

## Chạy kiểm thử và Skill riêng lẻ

```bash
python3 -m unittest discover -s app/tests -v
python3 -m unittest discover -s skills/request-triage/tests -v

python3 skills/request-triage/scripts/triage.py \
  skills/request-triage/examples/ready-feature.json
```

## Bản đồ tài liệu

- `docs/aim-roadmap.md` — bảng này tiến hóa thế nào qua từng module AIM.
- `docs/aim-progress.md` — checkpoint → artifact → bằng chứng hoàn thành.
- `docs/architecture.md` — cột, cổng duyệt và nguyên tắc thiết kế.
- `docs/decisions/` — quyết định phạm vi và lý do.
- `submissions/p01/` — gói bài P01: prompt, schema, 5 output mẫu, validator.
- `submissions/p02/` — gói bài P02: so sánh A/B zero-shot vs few-shot, holdout, evaluator.
- `submissions/s01/` — gói bài S01: validator chuẩn Agent Skill, test và bằng chứng cấu trúc.
- `submissions/s03/` — gói bài S03: kiểm thử trước/sau (outcome + trigger 28 prompt), regression test và review an toàn chuỗi cung ứng.
- `submissions/s04/` — gói bài S04: tối ưu `description` qua 4 vòng trong catalog 4 skill cạnh tranh (30 prompt + 8 ca mơ hồ).
- `submissions/s05/` — gói bài S05: runtime, `allowed-tools` tối thiểu, `--allowed-dir`, mã thoát `0`/`2`/`3` và 12 probe xác minh.
- `submissions/s06/` — gói bài S06: quy trình checklist, vòng lặp `Validate → Fix → Re-validate` giới hạn và log chạy thật có sửa lỗi.
- `submissions/s07/` — gói bài S07: sở hữu, SemVer `1.3.0`, changelog, chính sách deprecation/sunset, `CODEOWNERS`, PR template và CI.
- `mcp_server/` — MCP server JSON-RPC 2.0 `stdio` (Module 2): 6 tool strict schema, `resources`, `prompts`, phân quyền `allow`/`ask`/`deny`, secret scrubbing, idempotency và loop guard.
- `submissions/t01/`, `t02/`, `t03/` — bằng chứng Module 2 (đánh giá chọn tool 20 prompt, kiến trúc & stdio trace, threat model & log từ chối quyền).
- `agent/`, `.claude/agents/` — lớp Agent, Multi-agent & Orchestrator (Module 3): vòng lặp giới hạn, checkpoint/resume, hooks (`deny > ask > allow`), compaction/memory, subagent song song (`depth=1`), JSONL tracing, hợp đồng `M02`, `SimpleRouter` vs `OrchestratorWorkers`, `CircuitBreaker`, `EvaluatorOptimizer`.
- `submissions/a01..a08/`, `m01..m03/`, `o01..o03/` — bằng chứng Module 3 (14 checkpoint).
- `workflow_rag/`, `data/seed/adr/` — lớp Workflow, Harness & RAG (Module 4): chaining/routing, parallel evaluator, release-notes assistant có kill switch/SLO/cost report, 3-level SkillHarness, hybrid BM25+TF-IDF RAG (`PE 14`, `PE 15`, `AG 17`, `AG 18`).
- `submissions/w01..w03/`, `h01..h02/`, `r01..r02/` — bằng chứng Module 4 (7 checkpoint + `W04`).
- `skills/request-triage/` — Skill triage của Module 1.
- `evals/module1/` — bộ case và rubric đánh giá prompt/Skill của Module 1.
- `data/seed/` — 6 thẻ dữ liệu mẫu và chuẩn kỹ thuật của bảng.
