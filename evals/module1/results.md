# Kết quả eval Module 1

## Đo script xác định (2026-12-25)

Chạy `triage.py` trên 6 yêu cầu seed trong `data/seed/requests.json`:

| Yêu cầu | Độ đầy đủ | Rủi ro | Điểm ước lượng | Quyết định | Cổng |
|---|---:|---:|---:|---|---|
| REQ-001 Lọc trạng thái | 100 | 20 | 2 | `ready-for-spec` | auto |
| REQ-002 "Nhanh hơn" mơ hồ | 0 | 35 | 1 | `needs-info` | human |
| REQ-003 Auth + payment | 100 | 100 | 7 | `spec-review` | human |
| REQ-004 Mất bản nháp | 100 | 40 | 3 | `ready-for-spec` | auto |
| REQ-005 Nâng cấp thư viện test | 100 | 10 | 2 | `ready-for-spec` | auto |
| REQ-006 Migration xóa dữ liệu | 100 | 70 | 6 | `spec-review` | human |

Khớp kỳ vọng trong `cases.json`: **6/6**. Test tự động: **6/6 đạt**.

## Đo prompt trước/sau

Chưa chạy. Khi học checkpoint "Đánh giá & cải thiện prompt", chạy cùng bộ
case này với (a) một prompt tự do không có hợp đồng đầu vào/ra và (b) Skill
`request-triage`, chấm bằng `rubric.md`, rồi ghi bảng điểm tại đây. Không ghi
điểm ước đoán khi chưa chạy thật.
