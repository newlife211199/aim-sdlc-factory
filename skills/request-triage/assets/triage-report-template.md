# Triage {{id}} — {{title}}

- Loại: `{{type}}`
- Độ đầy đủ: **{{completeness_score}}/100**
- Rủi ro: **{{risk_score}}/100**
- Ước lượng: **{{estimate_points}} điểm**
- Quyết định: **{{decision}}**
- Trạm tiếp theo: `{{next_station}}` (cổng: `{{gate}}`)
- Lý do: {{rationale}}

## Thông tin còn thiếu
- {{missing_information_item_or_none}} <!-- Nếu rỗng: Không thiếu thông tin bắt buộc. -->

## Yếu tố rủi ro
- {{risk_reason_item_or_none}} <!-- Nếu rỗng: Không phát hiện yếu tố rủi ro cộng thêm. -->

## Hành động tiếp theo
<!-- Chỉ giữ lại đúng 1 dòng khớp với `decision` từ scripts/triage.py; xóa các nhánh còn lại:
  - needs-info: Giữ thẻ ở `intake`, chỉ hỏi lại các mục trong phần **Thông tin còn thiếu**.
  - spec-review: Viết spec và dừng tại `spec_gate` chờ người duyệt ghi tên + ghi chú.
  - ready-for-spec: Chuyển sang `spec` và bổ sung các mục thiếu nhẹ (nếu có).
-->
- [ ] {{next_action_for_matched_decision}}
