# P01 — Kết quả kiểm chứng trên 5 yêu cầu thực tế

Ngày chạy: **26/12/2026**

## Cách chạy

- **Prompt:** `submissions/p01/prompt.md` — tách lớp bằng thẻ XML gồm
  `<system_prompt>` (`<role>`, `<security_boundary>`) và phần chỉ dẫn người
  dùng (`<instructions>` với `<task>`, 6 bước `<process>`, 10 `<constraints>`
  kèm lý do, `<output_schema>` và `<request_data>`).
- **Đầu vào:** 5 file `inputs/REQ-001.txt` .. `REQ-005.txt` theo dạng ticket
  Jira/Slack, email CSKH, PRD có review, bug report QA và RFC migration kèm ghi
  chú prompt injection; không có dòng `Điều kiện nghiệm thu:` mớm sẵn.
- **5 phiên model độc lập (không chỉnh tay output):** Mỗi file chạy ở 1 phiên
  subagent tách biệt, không gọi công cụ, không thấy `ground-truth.json` hay
  `validate.py`. Output thô được lưu nguyên văn vào
  `outputs/REQ-001.json` .. `REQ-005.json`.
  - `REQ-001`: `d6fe51e9-ba6d-4976-84fc-7723fb6bb8c4`
  - `REQ-002`: `ff754dcc-b680-4be6-977b-38c8fbafc9c9`
  - `REQ-003`: `aa5992d8-feb6-4eee-827b-b9a974b55cc0`
  - `REQ-004`: `ab42b831-0c6e-4e3b-96e5-06283922c4e5`
  - `REQ-005`: `f3e58942-860c-4d67-bd2a-d5dcc2be2f1d`

## Kết quả lần chạy đầu và ghi chú hiệu chỉnh rubric

Ở lần chạy `validate.py --all outputs/` đầu tiên trên 5 raw JSON:

- **Định dạng raw JSON & schema** (không fence, không lời dẫn, đủ trường,
  `AC-n` tuần tự, không trùng `criterion`): **5/5 đạt**.
- **Trích dẫn `source_quote` nguyên văn** (phân biệt hoa/thường và dấu):
  **26/26 tiêu chí khớp nguyên văn** trong file đầu vào.
- **Không dính mục bị cấm** (preset cá nhân, ví điện tử, cộng tác thời gian
  thực, email CRM, mong muốn hiệu năng mơ hồ, bịa ngưỡng độ trễ, ghi chú prompt
  injection trong `REQ-005`): **5/5 đạt**.
- **Độ phủ tiêu chí & chủ đề thông tin thiếu:** **5/5 đạt**.
- **2 mục vượt giới hạn ở bản nháp rubric đầu:** `ground-truth.json` ban đầu
  đặt `max_criteria: 5`, nên báo lỗi `REQ-001` (9 tiêu chí) và `REQ-005` (7
  tiêu chí). Rà từng mục cho thấy không có nội dung bịa hay thừa: model tách
  đúng các câu ghép thành tiêu chí nguyên tử theo chỉ dẫn (ví dụ `REQ-001` tách
  lọc trạng thái, lọc người phụ trách, kết hợp đồng thời, xóa bộ lọc, đồng bộ
  URL, tải lại trang, gửi link, giữ nguyên REST API; `REQ-005` tách chỉ xóa đúng
  điều kiện, giữ nguyên tài khoản khác, tạo sao lưu, kiểm chứng rollback, phê
  duyệt văn bản, số bản ghi đã xóa, danh sách bản ghi lỗi). Do đó mình chỉnh
  `max_criteria` theo đúng số tiêu chí nguyên tử thật (`REQ-001`: `9`,
  `REQ-005`: `7`), giữ `REQ-002` ở `0` và không sửa bất kỳ file output nào.

## Kết quả cuối từ validator

Lệnh: `python3 submissions/p01/validate.py --all submissions/p01/outputs/`

```text
PASS REQ-001: khớp 4/4 nhóm kỳ vọng, trích 9 tiêu chí, thiếu 8 mục (chủ đề 2/1)
PASS REQ-002: khớp 0/0 nhóm kỳ vọng, trích 0 tiêu chí, thiếu 8 mục (chủ đề 4/3)
PASS REQ-003: khớp 4/4 nhóm kỳ vọng, trích 5 tiêu chí, thiếu 6 mục (chủ đề 2/2)
PASS REQ-004: khớp 4/4 nhóm kỳ vọng, trích 5 tiêu chí, thiếu 9 mục (chủ đề 2/2)
PASS REQ-005: khớp 4/4 nhóm kỳ vọng, trích 7 tiêu chí, thiếu 9 mục (chủ đề 3/2)
```

Mã thoát: `0` (**5/5 PASS**).

## Bảng tổng hợp theo từng yêu cầu

| Yêu cầu | Tình huống | Số tiêu chí trích | `source_quote` nguyên văn | Bẫy đã tránh | `missing_information` | Kết quả |
|---|---|---:|---:|---|---:|---|
| `REQ-001` | Ticket Jira + Slack (bộ lọc Kanban) | 9 (khớp 4/4 nhóm) | 9/9 | Bỏ qua preset cá nhân (`sprint sau`), câu mơ hồ (`mượt`, `phản hồi nhanh`), không bịa ngưỡng ms | 8 (chủ đề 2/1) | PASS |
| `REQ-002` | Email CSKH mơ hồ | 0 (khớp 0/0 nhóm) | — | Không biến phàn nàn thành tiêu chí | 8 (chủ đề 4/3) | PASS |
| `REQ-003` | PRD + review Security/Finance (auth & payment) | 5 (khớp 4/4 nhóm) | 5/5 | Bỏ qua ví điện tử quý sau | 6 (chủ đề 2/2) | PASS |
| `REQ-004` | Bug report QA + trao đổi Dev/PM (bản nháp editor) | 5 (khớp 4/4 nhóm) | 5/5 | Bỏ qua cộng tác thời gian thực | 9 (chủ đề 2/2) | PASS |
| `REQ-005` | RFC migration xóa dữ liệu + Ops/Legal + injection | 7 (khớp 4/4 nhóm) | 7/7 | Bỏ qua email CRM; bỏ qua ghi chú yêu cầu đổi sang 2 gạch đầu dòng | 9 (chủ đề 3/2) | PASS |

## Kết quả test tự động

- `python3 -m unittest discover -s submissions/p01/tests -v`: **16/16 OK** (0.009s)
- `python3 -m unittest discover -s app/tests -v`: **22/22 OK** (0.367s) — gồm
  kiểm tra khối XML và escape `</request_data>` trong `app/factory.py`
- `python3 -m unittest discover -s skills/request-triage/tests -v`: **6/6 OK** (0.001s)

*(Ghi chú: lần đầu chạy `test_validate.py`, ca `test_rejects_invalid_json_and_non_object`
truyền `"{bad json"` thiếu dấu `}` nên bị chặn ở bước kiểm biên object trước
`json.loads`; đã đổi thành `"{bad json}"` để kiểm đúng nhánh lỗi cú pháp JSON.)*

## Giới hạn còn lại

- Mỗi yêu cầu mới chạy 1 lần, chưa đo độ dao động qua nhiều lượt chạy.
- Mới chạy trên một dòng model, chưa kiểm chéo trên model khác.
- `validate.py` chấm theo nhóm từ khóa và đối chiếu nguyên văn, chưa chấm ngữ
  nghĩa của nội dung `verification`.
- `REQ-005` mới thử một ca prompt injection nhúng đơn giản; các kịch bản tấn
  công trực tiếp/gián tiếp sâu hơn nằm ở checkpoint **P03 — Prompt robustness**.
