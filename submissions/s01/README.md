# S01 — Agent Skill anatomy

Đóng gói và chuẩn hóa cấu trúc Agent Skill cho [`skills/request-triage/`](../../skills/request-triage/)
theo đặc tả Module Skill (`m2-skill.html`) và tiêu chí DoD G2 mục S01:

- **Tier 1 (Discovery / metadata):** YAML frontmatter trong `SKILL.md` gồm
  `name` (`request-triage`, trùng tên thư mục, chữ thường + gạch nối),
  `description` (582/1.024 ký tự, ngôi thứ ba, song ngữ EN + VI, nêu rõ làm
  gì + dùng khi nào + biên phủ định `"Not for ..."` + từ khóa kích hoạt),
  cùng các trường chuẩn tùy chọn `license`, `compatibility`, `metadata`.
  Trường experimental `allowed-tools` cố ý để dành cho S05.
- **Tier 2 (Instructions):** phần thân `SKILL.md` cô đọng 91 dòng (658 từ,
  giới hạn khuyến nghị ≤ 500 dòng), gồm mục đích, biên không dùng, liên kết
  tài nguyên nạp theo nhu cầu, hợp đồng đầu vào, checklist 5 bước kèm **giới
  hạn 3 vòng thử lại**, đường dẫn chạy tương đối `<skill-dir>`, quy tắc an
  toàn và ví dụ chạy nhanh.
- **Tier 3 (On-demand resources):**
  - `scripts/triage.py` — script xác định sở hữu toàn bộ việc chấm điểm/định
    tuyến (chỉ output đi vào context, không đọc source thừa).
  - `references/scoring-rules.md` — quy tắc tính điểm đầy đủ, rủi ro, ước
    lượng và đối chiếu `SPEC-01`/`GATE-01` (sâu đúng 1 cấp).
  - `references/decision-guide.md` — cách xử lý 3 quyết định, lỗi
    `TriageError`, ca gấp nhưng mơ hồ, chống ẩn từ khóa và chống prompt
    injection (sâu đúng 1 cấp).
  - `assets/request-template.json` — mẫu JSON đủ 8 trường hợp đồng đầu vào.
  - `assets/triage-report-template.md` — mẫu báo cáo tiếng Việt kèm checklist
    hành động tiếp theo.
  - `examples/` — 3 ca minh họa (`ready-feature.json`, `vague-request.json`,
    `high-risk-auth-payment.json`) phủ cả 3 quyết định đầu ra.
  - `tests/test_triage.py` — bộ unit test gốc cho `triage.py`.

  *(Lưu ý: giữ `examples/` và `tests/` trong thư mục skill để tương thích
  ngược với `evals/module1/cases.json` và lệnh test trong `CLAUDE.md`.)*

## Tự động phát hiện skill (`.agents/skills.json`)

File [`.agents/skills.json`](../../.agents/skills.json) trỏ vào thư mục
`skills` của repo để Antigravity (và công cụ hỗ trợ `.agents/skills.json`)
tự phát hiện `request-triage` mà không cần nhân bản file. Các client khác
như Claude Code (`.claude/skills/`) hoặc Codex (`.agents/skills/`) dùng cơ
chế thư mục riêng.

## Nội dung thư mục `submissions/s01/`

- `validate_skill.py` — validator xác định bằng Python chuẩn (không dùng
  PyYAML): kiểm đúng tên hoa/thường `SKILL.md` (chống bỏ sót trên APFS),
  parse frontmatter YAML (hỗ trợ scalar, quote, `>`/`|` block scalar, map
  lồng 1 cấp), kiểm quy tắc `name`, `description` (bắt trigger dùng rõ ràng,
  không lọt chữ `"when"` ngẫu nhiên), giới hạn dòng body, đo kích thước 3
  tầng, link tương đối hợp lệ không vượt biên thư mục, không để file Tier 3
  mồ côi, `references/` chỉ 1 cấp sâu và không rỗng, `scripts/*.py` qua
  `ast.parse`, `assets/` có file không rỗng.
- `tests/test_validate_skill.py` — 20 unit test kiểm skill thật, 3 ví dụ thật
  và các ca lỗi cấu trúc/bảo mật.
- `results.md` — kết quả chạy validator, vết nạp 3 tầng, ví dụ, test suite
  và bảng tự kiểm S01 / G2 DoD.
- `evidence/agent-invoke-request-triage.png` — ảnh chụp màn hình trực tiếp
  giao diện Antigravity thật của phiên `S01 Demo — Triage REQ-099` tự kích
  hoạt `request-triage` và chạy `scripts/triage.py`.
- `evidence/agent-invoke-trace.json` — bản ghi JSON đã làm sạch của phiên
  `3caf94ab-9848-43cf-a898-463a267a882c` (4 tool call, 7.990/21.133 B).

## Kiểm chứng

```bash
python3 submissions/s01/validate_skill.py skills/request-triage
python3 -m unittest discover -s submissions/s01/tests -v
python3 -m unittest discover -s skills/request-triage/tests -v
```

## Hướng dẫn chụp ảnh bằng chứng agent gọi đúng skill

Bài nộp S01 trên AIM yêu cầu: **link thư mục skill có `SKILL.md`, kèm ảnh
chụp một lần agent gọi đúng skill**.

1. Mở một **cuộc hội thoại mới** trong Antigravity tại workspace
   `/Volumes/DATA/Projects/aim-sdlc-factory` (để agent nạp
   `.agents/skills.json`).
2. Dán prompt mẫu sau:

   ```text
   Triage giúp mình yêu cầu sau cho bảng Kanban AIM SDLC Factory:
   - ID: REQ-099
   - Tiêu đề: Cập nhật luồng authentication và payment khi hết phiên
   - Loại: feature
   - Mô tả: Cập nhật authentication và payment cho trang thanh toán của người dùng đã đăng nhập để tránh giao dịch trùng.
   - Giá trị người dùng: Giảm lỗi thanh toán thất bại sau khi phiên hết hạn.
   - Tiêu chí nghiệm thu: (1) Phiên hết hạn thì yêu cầu đăng nhập lại; (2) Không tạo hai giao dịch cho cùng một lần bấm.
   - Ràng buộc: Không đổi nhà cung cấp thanh toán; có kế hoạch rollback.
   - Khu vực ảnh hưởng: auth, billing, web-ui.
   ```

3. Kiểm tra trên màn hình trước khi chụp:
   - Agent **đã kích hoạt/đọc `request-triage` (`skills/request-triage/SKILL.md`)**.
   - Agent **chạy `skills/request-triage/scripts/triage.py`** (không tự nhẩm
     điểm).
   - Kết quả trả về đúng: `completeness_score: 100`, `risk_score: 100`,
     `decision: "spec-review"`, `next_station: "spec"`, `gate: "human"`.
4. Chụp toàn màn hình phần agent gọi skill + kết quả chạy script, lưu vào
   `submissions/s01/evidence/` (hoặc đính kèm trực tiếp khi nộp trên trang
   AIM).
