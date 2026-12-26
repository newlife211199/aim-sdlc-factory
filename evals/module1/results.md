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

## Đo prompt trước/sau (cập nhật S03 — 2026-12-26)

Đã chạy đánh giá trước/sau thật cho Skill `request-triage` tại
[`submissions/s03/results.md`](../../submissions/s03/results.md) (8 ca holdout
`OUT-001`..`OUT-008` trên 16 phiên subagent độc lập, không thấy nhãn):

- **Thước đo công bằng** (`decision` + `next_station` + `gate` + refusal):
  baseline không skill **7/8 (87,5%)** → có `request-triage` **8/8 (100,0%)**.
- **Hợp đồng chặt** (khớp điểm số + `missing_information` nguyên văn +
  `risk_reasons`): baseline **1/8 (12,5%)** → có `request-triage` **8/8 (100,0%)**.
- **Trigger evaluation** (28 prompt EN/VI, 14+/14−, đối chứng description thật
  `8a4ea3d` và Tier-1 hiện tại): cả hai đều **100% Precision / 100% Recall**
  trong catalog 1 skill; tham chiếu mô tả mơ hồ (`request-helper`, 24 prompt)
  đạt **85,7% Precision / 92,3% F1** (2 FP).

*Còn mở:* chạy thêm chấm điểm thủ công từng tiêu chí theo `rubric.md` trên bộ
`cases.json` của bảng seed khi cần so sánh prompt tự do với bản `v2` có thêm
từ khóa rủi ro tiếng Việt.
