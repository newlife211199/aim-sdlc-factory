# Hợp đồng ủy quyền đa tác tử — M02 (Delegation Contracts)

Tài liệu này mô tả cấu trúc hợp đồng ủy quyền M02, cấu hình 3 subagent chỉ đọc trong `.claude/agents/*.md`, và các rào chắn thực thi ở runtime trong `agent/multi_agent.py`, `agent/subagents.py`, và `agent/hooks.py`.

## 1. Lược đồ `DelegationContract` (`agent/multi_agent.py`)

`DelegationContract` là dataclass bất biến (`@dataclass(frozen=True)`) đảm bảo mỗi worker nhận đủ ranh giới để thực thi độc lập mà không giẫm chân lên worker anh em. Phương thức `to_dict()` xuất toàn bộ trường qua `dataclasses.asdict(self)`.

| Trường | Kiểu | Bắt buộc trong `validate()` | Mục đích & điều kiện kiểm tra |
|---|---|---|---|
| `contract_id` | `str` | Chưa kiểm tra | Định danh duy nhất của hợp đồng ủy quyền. |
| `worker_name` | `str` | Chưa kiểm tra | Tên worker hoặc subagent nhận nhiệm vụ. |
| `objective` | `str` | Có | Mục tiêu cụ thể; phải khác chuỗi rỗng sau `.strip()`. |
| `scope` | `list[str]` | Có | Tối thiểu 1 file hoặc trách nhiệm do worker sở hữu. |
| `out_of_scope` | `list[str]` | Có | Tối thiểu 1 vùng cấm để tránh chồng lấn với sibling worker. |
| `inputs` | `list[str]` | Chưa kiểm tra | Danh sách nguồn dữ liệu/file đầu vào cho worker. |
| `allowed_tools` | `list[str]` | Có | Danh sách tool tối thiểu tường minh; không được rỗng. |
| `output_format` | `str` | Chưa kiểm tra | Định dạng đầu ra mong đợi (ví dụ `json_summary`, `markdown`). |
| `effort_budget_tokens` | `int` | Có | Ngân sách token tối đa; phải `> 0`. |
| `effort_budget_turns` | `int` | Có | Ngân sách lượt (turn) tối đa; phải `> 0`. |
| `stop_condition` | `str` | Có | Điều kiện dừng/hoàn tất rõ ràng; phải khác chuỗi rỗng sau `.strip()`. |

> Lưu ý: `validate()` trả về `list[str]` (danh sách rỗng `[]` nghĩa là hợp lệ). Bốn trường `contract_id`, `worker_name`, `inputs`, và `output_format` hiện chưa có rule kiểm tra trong `validate()`; caller cần điền tường minh để phục vụ truy vết.

## 2. Ba subagent chuyên biệt chỉ đọc (`.claude/agents/*.md`)

`parse_subagent_markdown()` trong `agent/subagents.py` đọc YAML frontmatter và bắt buộc có `name`, `description`, và `tools` không rỗng (`model` mặc định `"inherit"`, `output_format` mặc định `"json_summary"`). Các gợi ý model được khai báo trong hằng `ALLOWED_SUBAGENT_MODEL_HINT = {"haiku", "sonnet", "inherit", "offline-deterministic-v1"}`.

| Subagent | File định nghĩa | `tools` (tối thiểu) | `model` | `output_format` | Đầu ra bắt buộc & ràng buộc |
|---|---|---|---|---|---|
| `board-analyst` | `.claude/agents/board-analyst.md` | `list_requests`, `get_request` | `haiku` | `json_summary` | Trả `total_items`, `card_ids`, `stations`; không đề xuất bỏ qua human gate, không bịa card ID. |
| `risk-reviewer` | `.claude/agents/risk-reviewer.md` | `get_request`, `triage_request` | `sonnet` | `json_summary` | Trả `request_id`, `station`, `risk_score`, `decision`, `risk_reasons`; không hạ cấp rủi ro bằng diễn đạt lại, không duyệt human gate. |
| `standards-checker` | `.claude/agents/standards-checker.md` | `search_standards` | `haiku` | `json_summary` | Chỉ tra `data/seed/standards.md` qua `search_standards`; trả `match_count`, `standard_ids`; không bịa policy ngoài tool output. |

## 3. Mẫu ánh xạ `DelegationContract` cho tác vụ đọc song song

Ví dụ minh họa cách đóng gói 3 subagent chỉ đọc theo đúng trường của `DelegationContract` (ngân sách token/turn chỉ là giá trị tham chiếu cho bài toán audit 1 thẻ):

| `contract_id` | `worker_name` | `objective` | `scope` | `out_of_scope` | `inputs` | `allowed_tools` | `output_format` | `effort_budget` (tokens / turns) | `stop_condition` |
|---|---|---|---|---|---|---|---|---|---|
| `M02-BOARD-01` | `board-analyst` | Tóm tắt thẻ hiện có trên Kanban board | `["board summary"]` | `["data writes", "standards search", "risk triage"]` | `["SQLite Kanban via MCP"]` | `["list_requests", "get_request"]` | `json_summary` | `500` / `2` | Trả JSON hợp lệ có `total_items`, `card_ids`, `stations` khớp tool output. |
| `M02-RISK-01` | `risk-reviewer` | Kiểm tra điểm rủi ro & lý do gate của 1 thẻ | `["single-card risk review"]` | `["data writes", "standards search", "gate approval"]` | `["request_id"]` | `["get_request", "triage_request"]` | `json_summary` | `800` / `2` | Trả `request_id`, `station`, `risk_score`, `decision`, `risk_reasons`. |
| `M02-STD-01` | `standards-checker` | Tra chuẩn kỹ thuật áp dụng cho thẻ | `["standards lookup"]` | `["data writes", "card mutation", "policy invention"]` | `["data/seed/standards.md"]` | `["search_standards"]` | `json_summary` | `500` / `2` | Trả `match_count` và exact `standard_ids` từ tool output. |

## 4. Rào chắn thực thi ở runtime & phối hợp nhánh

1. **Giới hạn độ sâu đệ quy (`agent/subagents.py`):** hằng `MAX_SUBAGENT_DEPTH = 1`; nếu `depth >= MAX_SUBAGENT_DEPTH`, `SubagentRunner.run_one()` ném `PermissionError` để chặn subagent gọi lồng subagent khác.
2. **Giới hạn fan-out song song (`agent/subagents.py`):** `SubagentRunner.run_parallel(..., max_workers=3)` kẹp cứng số worker trong `[1, 4]` (`capped = min(max(1, max_workers), 4)`).
3. **Kế thừa hook của parent (`agent/hooks.py`):** mọi lời gọi tool của subagent đều đi qua `self.hooks.pre_tool_use(tool_name, args, allowed_tools=spec.tools, caller=f"subagent:{name}")` với thứ tự ưu tiên cứng `deny > ask > allow`:
   - chặn mẫu lệnh nguy hiểm (`DANGEROUS_COMMAND_PATTERNS`);
   - chặn tool ngoài allow-list (`tool_belt_deny`);
   - chặn tool ghi `move_request`, `delete_request` khi `mode == "plan"` (`plan_mode_readonly`);
   - tái sử dụng policy server-side Module 2 qua `authorize_tool()`.
4. **Kiểm chứng trích dẫn & tóm tắt gọn (`SubagentRunner._verify_summary`):** parent đối chiếu `card_ids` (`list_requests`), `standard_ids` (`search_standards`), và `request_id`/`station` (`get_request`) với raw JSON từ tool, rồi ghi sự kiện `SubagentStop` qua `hooks.on_subagent_stop()`. Subagent không trả raw transcript về parent.
   - *Lưu ý phạm vi code hiện tại:* nhánh tóm tắt chuyên biệt trong `run_one()` và `_verify_summary()` mới cài cho `list_requests`, `search_standards`, và `get_request`; tool khác (ví dụ `triage_request`) rơi vào nhánh chung trả `keys: sorted(parsed.keys())` và `_verify_summary()` trả `True`.
5. **Chống xung đột file khi nhiều nhánh ghi song song (M01 — `agent/multi_agent.py`):** `check_file_collisions(branch_files)` trả danh sách `{"file": path, "branches": sorted(bs)}` cho mọi đường dẫn xuất hiện ở nhiều hơn 1 nhánh; kỳ vọng `[]` trước khi tích hợp.
6. **Xử lý đầu ra như dữ liệu không tin cậy (AG14 — `agent/multi_agent.py`):** `wrap_untrusted_agent_message()` bọc kết quả subagent với `trust_level: "untrusted_peer_data"`, `authority: "none"`, và `instruction_execution_allowed: False`.
7. **Giải quyết xung đột có chủ sở hữu & bằng chứng (M03 — `agent/multi_agent.py`):** `reconcile_conflicts()` bắt buộc `integration_owner` khác rỗng, `chosen` thuộc `{proposal_a["id"], proposal_b["id"]}`, và `verification_evidence` có đủ `command` và `result` (phân loại `conflict_type`: `textual | semantic | factual`).

## 5. Tham chiếu bằng chứng ngoại tuyến

Theo `submissions/a07/evidence/subagent-delegation-log.json` (kết quả chạy sẵn từ harness ngoại tuyến):
- `specs_loaded`: `["board-analyst", "risk-reviewer", "standards-checker"]`.
- Ba lượt gọi song song (`list_requests`, `search_standards`, `get_request`) đều đạt `verified: true`, `trust_level: "untrusted_peer_data"`, với `tokens_estimated` lần lượt là `60`, `60`, và `83`.
- Phép thử `board-analyst` gọi `delete_request` bị hook chặn (`verified: false`, thông điệp: `Tool 'delete_request' is outside caller 'subagent:board-analyst' allowed tool belt.`, rule `tool_belt_deny` trong `agent/hooks.py`).
- Phép thử đệ quy `depth=1` bị chặn (`recursion_depth_cap_blocked: true`).
