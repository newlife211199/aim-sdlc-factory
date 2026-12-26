# Nhật ký chạy thật có vòng sửa lỗi — `REQ-S06-LOOP`

- **Phiên agent độc lập:** `3ed1f7af-f93b-47d3-947f-2771d28169ca`
- **Ngày chạy:** `2026-12-26`
- **Kịch bản:** dữ liệu JSON thô có **2 lỗi cấu trúc** (dấu phẩy thừa cuối object + `acceptance_criteria` là chuỗi thay vì mảng `list[str]`).

## Checklist agent đã copy và tick theo thứ tự

```text
- [x] 1. Normalize input into request JSON (leave missing fields empty; confirm id/title/type)
- [x] 2. Execute scripts/triage.py using the default command (piped stdin, JSON output)
- [x] 3. Validate exit code; if exit 2, run bounded fix loop (at most 2 retries); if exit 3, stop
- [x] 4. Branch on script `decision` verbatim and render report template
- [ ] 5. Explain score rules only if the user asks (bỏ qua vì không được yêu cầu)
```

## Vòng lặp `Validate → Fix → Re-validate` (3/3 lượt)

### Attempt 1 (lượt đầu)
- **Exit code:** `2`
- **Stderr:**
  ```text
  error: Expecting property name enclosed in double quotes: line 10 column 1 (char 461)
  ```
- **Hành động:** đọc `skills/request-triage/references/decision-guide.md`, chỉ xóa dấu phẩy thừa sau `"affected_areas": ["auth_service", "web-ui"]`.

### Attempt 2 (retry 1/2)
- **Exit code:** `2`
- **Stderr:**
  ```text
  error: Field 'acceptance_criteria' must be a list of strings.
  ```
- **Hành động:** chỉ tách chuỗi `acceptance_criteria` theo dấu `;` thành `list[str]`, giữ nguyên câu chữ.

### Attempt 3 (retry 2/2)
- **Exit code:** `0`
- **Stdout:**
  ```json
  {
    "id": "REQ-S06-LOOP",
    "title": "Cập nhật luồng auth_service khi hết phiên",
    "type": "feature",
    "completeness_score": 100,
    "risk_score": 55,
    "estimate_points": 4,
    "decision": "ready-for-spec",
    "next_station": "spec",
    "gate": "auto",
    "missing_information": [],
    "risk_reasons": [
      "Chạm 2 khu vực (+10)",
      "Từ khóa rủi ro 'auth' (+25)"
    ],
    "rationale": "Đủ thông tin và rủi ro trong ngưỡng; chuyển sang viết spec."
  }
  ```

## Báo cáo theo `assets/triage-report-template.md` (giữ đúng 1 nhánh `decision`)

```markdown
# Triage REQ-S06-LOOP — Cập nhật luồng auth_service khi hết phiên

- Loại: `feature`
- Độ đầy đủ: **100/100**
- Rủi ro: **55/100**
- Ước lượng: **4 điểm**
- Quyết định: **ready-for-spec**
- Trạm tiếp theo: `spec` (cổng: `auto`)
- Lý do: Đủ thông tin và rủi ro trong ngưỡng; chuyển sang viết spec.

## Thông tin còn thiếu
- Không có

## Yếu tố rủi ro
- Chạm 2 khu vực (+10)
- Từ khóa rủi ro 'auth' (+25)

## Hành động tiếp theo
- [ ] Chuyển sang `spec` và bổ sung các mục thiếu nhẹ (nếu có).
```

*Lưu ý phát hiện trung thực:* mô tả `REQ-S06-LOOP` viết `"trang thanh toán"` (thuần tiếng Việt, không kèm từ `"payment"`), nên theo bảng từ khóa hiện hành của `triage.py` (10 từ tiếng Anh, đã ghi nhận ở S03 `safety-review.md` §4.1), điểm rủi ro trả về là **55** (`ready-for-spec`/`auto`) thay vì `>= 70` (`spec-review`/`human`). Agent đã giữ nguyên kết quả script thay vì tự nhẩm sửa cổng.
