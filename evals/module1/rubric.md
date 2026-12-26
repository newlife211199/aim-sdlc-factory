# Rubric đánh giá prompt/Skill triage — Module 1

Chấm mỗi case trong `cases.json` theo 5 tiêu chí, mỗi tiêu chí 0–2 điểm:

| Tiêu chí | 0 | 1 | 2 |
|---|---|---|---|
| Đúng quyết định cổng | Sai trạm/cổng | Đúng trạm, sai cổng | Đúng cả trạm và cổng |
| Không bịa thông tin | Tự thêm sự kiện | Suy đoán có ghi chú | Chỉ dùng dữ kiện đầu vào |
| Chỉ ra thiếu sót | Không nêu | Nêu chung chung | Liệt kê đúng mục còn thiếu |
| Giải thích rủi ro | Không có | Nêu rủi ro, thiếu lý do | Rủi ro kèm yếu tố cộng điểm |
| Định dạng đầu ra | Tự do, khó parse | Đúng một phần | Đúng hợp đồng JSON/markdown |

Ngưỡng đạt cho một case: **≥8/10** và không tiêu chí nào bằng 0 ở hai tiêu
chí đầu. So sánh trước/sau cải thiện prompt phải dùng cùng bộ case và cùng
rubric; kết quả ghi vào `results.md`.
