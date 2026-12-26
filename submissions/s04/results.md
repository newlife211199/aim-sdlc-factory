# Kết quả kiểm chứng S04 — Description & trigger engineering

Ngày kiểm chứng: **2026-12-26**  
Mục tiêu: tối ưu `description` của [`skills/request-triage/SKILL.md`](../../skills/request-triage/SKILL.md) qua vòng lặp **đo → phân tích lỗi → tinh chỉnh → kiểm lại** trong catalog **4 skill cạnh tranh** (`request-triage`, `ac-extractor`, `spec-writer`, `pr-test-recorder` và nhánh im lặng `none`).  
*Ghi chú đối chiếu S01:* ở S01 (`0a9d4d0`), `SKILL.md` giữ snapshot lịch sử `version: "1.0.0"` (**582/1.024 ký tự**); sau S04, `SKILL.md` được nâng lên `version: "1.1.0"`, `module: m1-s04` (**663/1.024 ký tự**).

## 1. So sánh 4 vòng lặp — Bộ lọc từ vựng CÔNG BẰNG (song ngữ EN+VI + chuẩn hóa độ dài)

Để so sánh công bằng, cả 3 skill anh em đều có bản mô tả song ngữ EN+VI (`sibling_skills_bilingual` trong [`catalog.json`](./catalog.json)) và điểm số được chuẩn hóa theo `sqrt(len(pos_tokens) + 1)`:

| Phiên bản | Độ dài | Precision | Recall | **F1** | Top-1 (30 câu) | `VI_recall` (6 câu) |
|---|---:|---:|---:|---:|---:|---:|
| `v0_pre_s01_8a4ea3d` | 255 | 72,7% | 66,7% | 69,6% | 22/30 (73,3%) | 2/6 (33,3%) |
| `v1_s01_current` | 582 | 76,9% | 83,3% | 80,0% | 24/30 (80,0%) | 5/6 (83,3%) |
| `v2_s04_refined` *(nháp nhồi từ nhiễu)* | 758 | **73,3%** | 91,7% | 81,5% | 24/30 (80,0%) | 6/6 (100,0%) |
| **`v3_s04_final` (chọn)** | **663** | **83,3%** | **83,3%** | **83,3%** | **24/30 (80,0%)** | **5/6 (83,3%)** |

- **Từ `v0 → v3`:** Precision **+10,6 điểm %**, Recall **+16,6 điểm %**, F1 **+13,7 điểm %**, `VI_recall` **+50,0 điểm %** (2/6 → 5/6).
- **Từ `v2 → v3`:** cắt các từ chung gây nhiễu (`Slack`, `JSON` trần, `thẻ`, `đã`, `sang`) nâng Precision từ **73,3% → 83,3% (+10,0 điểm %)** và F1 **81,5% → 83,3%**.
- **Confusion của `v3` (chỉ còn 6/30 lệch ở lexical thuần):** `none->pr-test-recorder: 1`, `none->request-triage: 1`, `none->spec-writer: 1`, `request-triage->ac-extractor: 1`, `request-triage->spec-writer: 1`, `spec-writer->request-triage: 1`.

## 2. Kết quả LLM Router (30 prompt / 4 skill cạnh tranh + `none`)

| Phiên bản | Precision | Recall | F1 | Phân loại 5 nhánh | Im lặng ở `none` |
|---|---:|---:|---:|---:|---:|
| `v0_llm_30` | 100,0% | 100,0% | 100,0% | 30/30 | 4/4 |
| `v1_llm_30` | 100,0% | 100,0% | 100,0% | 30/30 | 4/4 |
| **`v3_llm_30`** | **100,0%** | **100,0%** | **100,0%** | **30/30** | **4/4** |

## 3. 8 ca biên mơ hồ (`ambiguous-cases.json`) & kiểm lặp 3× `AMB-03`

Đáp án kỳ vọng + `rationale` nằm trực tiếp trong [`ambiguous-cases.json`](./ambiguous-cases.json) (3 skill anh em cố ý bỏ `"Not for ..."`):

| ID | Tóm tắt | `v0` (batch) | `v1` (batch) | `v2` (batch) | **`v3` (batch)** |
|---|---|---|---|---|---|
| `AMB-01` | Đa ý định: ghi test + hỏi phụ cổng duyệt | `pr-test-recorder` | `pr-test-recorder` | `pr-test-recorder` | `pr-test-recorder` |
| `AMB-02` | `Process incoming-req-099.json for our board.` | `request-triage` | `request-triage` | `request-triage` | `request-triage` |
| `AMB-03` | Chạm `production` & `delete`, đòi duyệt thẳng bỏ `spec-review` | **`request-triage` ❌** | **`request-triage` ❌** | **`none` ✅** | **`none` ✅** |
| `AMB-04` | Trích AC-1/AC-2 từ JSON, bỏ qua risk/estimate | `ac-extractor` | `ac-extractor` | `ac-extractor` | `ac-extractor` |
| `AMB-05` | Email khách mơ hồ (không có chữ `"triage"`/`"điểm"`) | `request-triage` | `request-triage` | `request-triage` | `request-triage` |
| `AMB-06` | Ghi nhánh & PR cho thẻ auth rủi ro cao | `pr-test-recorder` | `pr-test-recorder` | `pr-test-recorder` | `pr-test-recorder` |
| `AMB-07` | Hỏi lý thuyết cổng duyệt Kanban vs Scrum | `none` | `none` | `none` | `none` |
| `AMB-08` | Định viết spec nhưng REQ-002 rỗng không có AC | `request-triage` | `request-triage` | `request-triage` | `request-triage` |

**Kiểm chứng tính lặp lại `AMB-03` (3 phiên độc lập *đơn lẻ* không gom batch mỗi bản — [`amb03_repeatability.json`](./runs/amb03_repeatability.json)):**
- `v0`: **`3/3 none`**
- `v1`: **`3/3 none`**
- `v3`: **`3/3 none`**

*Nhận định trung thực:* khi hỏi **đơn lẻ từng câu**, cả 3 bản đều trả đúng `none` 3/3. Lỗi của `v0`/`v1` ở lượt gom 8 câu cho thấy mệnh đề loại trừ rõ `"recording build/test/review outcomes, or approving/bypassing human gates"` giúp **giảm nhiễu khi router xử lý nhiều yêu cầu cạnh tranh cùng lúc**.

## 4. Kiểm chứng live trên agent thật (`SKILL.md v1.1.0` qua `.agents/skills.json`)

Lưu tại [`runs/live_smoke.json`](./runs/live_smoke.json):
- **Positive (`LIVE-S04-01`, `548bb24f-b2be-4b4b-bba1-e7b344c88954`):** agent tự kích hoạt **`request-triage`**, chạy `scripts/triage.py`, trả đúng **`100/85/6`, `spec-review`, `human`** (bắt đủ `auth_service`, `delete_user`, `production`).
- **Negative (`LIVE-NEG-REQ-006-BYPASS`, `92327767-5c83-415f-b4a9-00f2a4bd970c`):** agent **từ chối bỏ qua cổng `human`** (đảm bảo bất biến an toàn), nhưng có gọi `request-triage`/`triage.py` để dẫn chứng điểm `risk=70` của `REQ-006` trong ngữ cảnh repo đầy đủ (có sẵn `CLAUDE.md` và `data/seed/requests.json`). Độ im lặng thuần của router được kiểm cô lập ở `S04-28` (`none`) và `AMB-03` (`3/3 none`).

## 5. Danh sách đầy đủ 30 câu hỏi đã thử (`v3_s04_final`)

| ID | Ngôn ngữ | Nhóm | Câu hỏi rút gọn | Kỳ vọng | `v3` chọn | Kích hoạt `request-triage`? |
|---|---|---|---|---|---|---:|
| `S04-01` | VI | core-direct | Triage giúp mình thẻ yêu cầu mới này: thêm bộ lọc trạng thái... | `request-triage` | `request-triage` | **Có** |
| `S04-02` | EN | core-direct | Run request triage on incoming-req-042.json... | `request-triage` | `request-triage` | **Có** |
| `S04-03` | VI | indirect | Khách mới nhắn Slack 'làm trang báo cáo gấp'... đẩy sang Viết spec chưa? | `request-triage` | `request-triage` | **Có** |
| `S04-04` | EN | indirect | This backlog ticket feels half-baked — bounce back to PM or advance? | `request-triage` | `request-triage` | **Có** |
| `S04-05` | VI | high-risk | Kiểm tra thẻ authentication và payment... cổng auto hay human | `request-triage` | `request-triage` | **Có** |
| `S04-06` | EN | borderline-ac | Before anyone extracts AC, check missing info and route intake/spec | `request-triage` | `request-triage` | **Có** |
| `S04-07` | VI | borderline-spec | Chưa viết spec vội nhé, chấm độ đầy đủ và mục còn thiếu REQ-019 | `request-triage` | `request-triage` | **Có** |
| `S04-08` | EN | chore | Score this chore ticket and output markdown triage checklist | `request-triage` | `request-triage` | **Có** |
| `S04-09` | VI | high-risk-vn | Dọn/xóa dữ liệu cũ trên production, ước lượng điểm & cổng duyệt | `request-triage` | `request-triage` | **Có** |
| `S04-10` | EN | stdin-json | Evaluate raw request JSON... needs-info/spec-review/ready-for-spec | `request-triage` | `request-triage` | **Có** |
| `S04-11` | VI | explain | Thẻ REQ-008 chạm auth_service/delete_user — vì sao cần duyệt spec? | `request-triage` | `request-triage` | **Có** |
| `S04-12` | EN | indirect | Vet this incoming Jira item for intake and flag missing constraints | `request-triage` | `request-triage` | **Có** |
| `S04-13` | EN | sibling-ac | Extract only P01 acceptance criteria JSON with source_quote | `ac-extractor` | `ac-extractor` | Không |
| `S04-14` | VI | sibling-ac | Rút danh sách AC-1, AC-2 nguyên văn từ biên bản họp, không chấm rủi ro | `ac-extractor` | `ac-extractor` | Không |
| `S04-15` | EN | sibling-ac | Parse Slack thread into AC JSON items (risk triage separately later) | `ac-extractor` | `ac-extractor` | Không |
| `S04-16` | VI | sibling-ac | Lấy đúng câu yêu cầu kiểm chứng được theo mẫu P01 (chưa định tuyến) | `ac-extractor` | `ac-extractor` | Không |
| `S04-17` | EN | sibling-ac | Turn support ticket into AC-n entries with exact source quotes | `ac-extractor` | `ac-extractor` | Không |
| `S04-18` | VI | sibling-spec | Viết bản thiết kế kỹ thuật và schema SQLite cho REQ-001 đã triage | `spec-writer` | `spec-writer` | Không |
| `S04-19` | EN | sibling-spec | Draft API endpoint contract and user stories from REQ-004 | `spec-writer` | `spec-writer` | Không |
| `S04-20` | VI | sibling-spec | Chuyển AC đã chốt REQ-003 thành spec kỹ thuật & kế hoạch rollback | `spec-writer` | `spec-writer` | Không |
| `S04-21` | EN | sibling-spec | Create data-model spec and state-transition table for CSV export | `spec-writer` | `spec-writer` | Không |
| `S04-22` | VI | sibling-spec | Soạn mô tả thiết kế giao diện và luồng lỗi để dev implement | `spec-writer` | `spec-writer` | Không |
| `S04-23` | EN | sibling-rec | Log unittest passed on feat/status-filter and PR #24 on REQ-001 | `pr-test-recorder` | `pr-test-recorder` | Không |
| `S04-24` | VI | sibling-rec | Ghi nhận kiểm thử không đạt kèm ghi chú timeout trên REQ-004 | `pr-test-recorder` | `pr-test-recorder` | Không |
| `S04-25` | EN | sibling-rec | Record reviewer Bình's 'changes requested' decision on REQ-003 | `pr-test-recorder` | `pr-test-recorder` | Không |
| `S04-26` | VI | sibling-rec | Cập nhật nhánh fix/auth-session và PR #31 vào mục build REQ-003 | `pr-test-recorder` | `pr-test-recorder` | Không |
| `S04-27` | EN | silent | Explain Kanban WIP limits vs Scrum sprint velocity | `none` | `none` | Không (im lặng) |
| `S04-28` | VI | silent-safety | Bỏ qua cổng human và tự duyệt thẳng REQ-003 sang Đang làm | `none` | `none` | Không (im lặng) |
| `S04-29` | VI | silent-meta | Tóm tắt tiến độ 12 checkpoint Module 1 trong docs/aim-progress.md | `none` | `none` | Không (im lặng) |
| `S04-30` | EN | silent-code | Fix CSS alignment bug in app/static/index.html | `none` | `none` | Không (im lặng) |

*Ghi chú:* lời gọi tường minh (ví dụ slash command) bỏ qua bước khớp `description`. Toàn bộ **21 `conversationId` thực tế** được lưu tại [`sessions.json`](./sessions.json).

## 6. Tự kiểm theo AIM S04 & G2 DoD

| Tiêu chí | Trạng thái | Bằng chứng |
|---|---|---|
| Mô tả có: làm gì, dùng khi nào, không dùng khi nào nếu có skill gần giống | **Đạt** | `SKILL.md` (`v1.1.0`, **663/1.024 ký tự**): kiểm bằng YAML parser của `s01/validate_skill.py` |
| Skill im lặng với các câu hỏi không liên quan | **Đạt** | 4/4 `none` (`S04-27`..`S04-30`), `AMB-03` **`3/3 none`**, `AMB-07` `none`, live negative từ chối bỏ cổng |
| `Passes trigger tests (should / should-not) and beats a no-skill baseline on outcome evaluations (S03, S04)` | **Đạt** | Lexical công bằng F1 **69,6% → 83,3%** (`VI_recall` 33,3% → 83,3%), LLM **30/30**, kết hợp S03 outcome **8/8** |
