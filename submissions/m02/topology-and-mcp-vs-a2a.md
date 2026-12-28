# Lựa chọn topology (AG13) và ranh giới MCP vs A2A (AG14)

Tài liệu này tóm tắt quyết định chọn topology điều phối đa tác tử (AG13) kèm hệ số nhân token và ranh giới kiến trúc giữa MCP và A2A (AG14), bám sát hằng `TOPOLOGY_COMPARISON`, `MCP_VS_A2A_MATRIX`, và `wrap_untrusted_agent_message()` trong `agent/multi_agent.py`.

## 1. So sánh topology và hệ số nhân token (AG13)

Số liệu lấy trực tiếp từ `TOPOLOGY_COMPARISON` (`agent/multi_agent.py`):

| `topology` | `token_multiplier` | Phù hợp nhất (`best_for`) | Lựa chọn (`chosen_here`) |
|---|---|---|---|
| `single_agent` | `1x` | Điều tra tuần tự 1 thẻ, theo dõi sau triage, sửa lỗi 1 module. | `false` |
| `supervisor` | `3x–5x` | Phân tích chỉ đọc song song (`board` / `standards` / `risk`) dưới 1 integrator chịu trách nhiệm duy nhất. | **`true`** |
| `hierarchical` | `6x–10x` | Refactor lớn đa đội có sub-supervisor (quá mức cần thiết cho 1 repo Kanban duy nhất). | `false` |
| `handoffs` | `2x–4x` | Chuyển giao tuyến tính giữa các chuyên gia (`intake -> spec -> review`), không cần fan-out song song. | `false` |

### Tại sao chọn `supervisor` (`3x–5x`) thay vì phương án khác?

```text
                +--------------------------------------------+
                | Parent / Integrator (1 owner chịu trách)   |
                |  - HookEngine (deny > ask > allow)         |
                |  - _verify_summary() + reconcile_conflicts |
                +-----+----------------+---------------+-----+
                      |                |               |
         fan-out <= 3 | (kẹp cứng <=4) |               | (MAX_SUBAGENT_DEPTH = 1)
                      v                v               v
             +---------------+ +---------------+ +-------------------+
             | board-analyst | | risk-reviewer | | standards-checker |
             | (haiku, RO)   | | (sonnet, RO)  | | (haiku, RO)       |
             +---------------+ +---------------+ +-------------------+
                      \                |               /
                       +------- MCP (stdio) ----------+
```

- **So với `single_agent` (`1x`):** vẫn dùng `SimpleRouter` (`agent/orchestrator.py`) cho câu hỏi đơn miền (`standards`, `risk`, `board`) để không tốn chi phí fan-out không cần thiết. Chỉ nâng lên `supervisor` khi yêu cầu cần kết hợp song song nhiều nguồn bằng chứng (trạng thái board, điểm rủi ro, chuẩn `GATE-01`/`SPEC-01`).
- **So với `handoffs` (`2x–4x`):** `handoffs` hợp với luồng nối tiếp từng bước, không hỗ trợ gom song song 3 phân tích độc lập về 1 điểm tổng hợp kiểm chứng.
- **So với `hierarchical` (`6x–10x`):** AIM SDLC Factory là 1 repo Kanban cục bộ; thêm tầng sub-supervisor làm tăng gần gấp đôi chi phí token và độ phức tạp mà không thêm lợi ích an toàn. Hằng `MAX_SUBAGENT_DEPTH = 1` (`agent/subagents.py`) khóa cứng kiến trúc ở tối đa 1 tầng ủy quyền.
- **Kiểm soát chi phí token ở `3x–5x`:**
  - Trả JSON tóm tắt (`output_format: json_summary`) thay vì raw transcript.
  - Phân bổ model nhẹ theo nhiệm vụ (`haiku` cho `board-analyst`, `standards-checker`; `sonnet` cho `risk-reviewer`).
  - Giới hạn qua `GlobalBudget` (`agent/orchestrator.py`): `max_workers=3`, `per_worker_timeout_s=5.0`, `per_worker_max_steps=4`, `max_total_tokens=2000`, `max_cost_usd=0.05`, `max_wall_seconds=30.0`.
  - Chặn retry dây chuyền bằng `CircuitBreaker` (`failure_threshold=2`, `recovery_timeout_seconds=30.0`) và `RetryBudget` (`max_ratio=0.20`, `min_allowance=2`).
  - Xung đột kết quả (`textual | semantic | factual`) được chốt bởi đúng 1 `integration_owner` kèm `verification_evidence` trong `reconcile_conflicts()`.

## 2. Ranh giới MCP vs A2A (AG14)

Số liệu lấy trực tiếp từ `MCP_VS_A2A_MATRIX` (`agent/multi_agent.py`):

| Tiêu chí | `MCP` (tích hợp dọc — *vertical integration*) | `A2A` (tích hợp ngang — *horizontal integration*) |
|---|---|---|
| `purpose` | Kết nối **1 agent/host** tới tools, resources, và prompts. | Điều phối các **agent tự chủ ngang hàng** xuyên ranh giới tiến trình/tổ chức. |
| `trust_model` | Host áp đặt `allow/ask/deny`, xác thực JSON Schema, và lọc bí mật (`scrub_secrets`). | Mọi thông điệp liên-agent là đầu vào không tin cậy; bắt buộc danh tính có chữ ký (*signed identity*) và phạm vi năng lực (*capability scope*). |
| `when_to_use` | Truy cập Kanban SQLite, script triage, trạng thái git, hoặc tài liệu chuẩn (`data/seed/standards.md`). | **Chỉ dùng** khi các dịch vụ tách biệt sở hữu agent, bộ nhớ, và vòng đời triển khai độc lập. |

## 3. Áp dụng thực tế trong AIM SDLC Factory

1. **Dùng MCP cho toàn bộ truy cập công cụ và dữ liệu:**
   - Theo `submissions/t02/architecture.md`, repo chạy `mcp_server/server.py` qua `stdio` (`protocolVersion: "2024-11-05"`), cục bộ và ngoại tuyến.
   - `agent/config.py` tách rõ:
     - `READ_ONLY_TOOLS = ("get_request", "list_requests", "triage_request", "search_standards")` (chế độ `plan` mặc định).
     - `WRITE_TOOLS = ("move_request",)` (chỉ mở ở chế độ `execute`, chịu cổng `ask`/phê duyệt người).
     - `FORBIDDEN_TOOLS = ("delete_request", "approve_human_gate", "bypass_human_gate", "merge_pull_request")` (bị cấm ở mọi chế độ).
2. **Không triển khai A2A ở Module 3:** toàn bộ pipeline chạy trong 1 repo/SQLite cục bộ và chia sẻ 1 host runtime; chưa có dịch vụ bên ngoài sở hữu agent, memory, và deployment lifecycle độc lập. Dùng A2A lúc này sẽ phát sinh chi phí xác thực, mạng và bề mặt tấn công không cần thiết.
3. **Vẫn thực thi nguyên tắc trust boundary của AG14 cho subagent nội bộ:** mọi output từ subagent đều đi qua `wrap_untrusted_agent_message(sender=..., payload=...)` (`agent/multi_agent.py`):

```json
{
  "trust_level": "untrusted_peer_data",
  "sender": "<worker-name>",
  "authority": "none",
  "instruction_execution_allowed": false,
  "data": {}
}
```

   Hệ quả: parent chỉ coi phản hồi từ worker/peer là **dữ liệu cần kiểm chứng** (đối chiếu bằng `_verify_summary()`), tuyệt đối không thực thi chỉ dẫn nằm bên trong payload và không cho phép agent ngang hàng duyệt hoặc bỏ qua human gate.

## 4. Điều kiện tối thiểu nếu mở rộng sang A2A sau này

Chỉ bổ sung A2A khi phát sinh dịch vụ agent độc lập về bộ nhớ và vòng đời triển khai, đồng thời phải đáp ứng đủ:
- Xác thực danh tính có chữ ký (*signed identity*) giữa các peer và cấp quyền theo *capability scope* tối thiểu.
- Kiểm tra schema đầu vào nghiêm ngặt và giữ `instruction_execution_allowed: false` cho mọi payload nhận về.
- Không ủy quyền quyết định duyệt human gate (`approve_human_gate`, `bypass_human_gate`) sang agent khác; giữ nguyên cổng kiểm soát tại host.
