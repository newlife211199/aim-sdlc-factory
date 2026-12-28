# Đối chiếu `L2c → L3a Technical Skills Roadmap v1.1`

Tài liệu này ánh xạ **đầy đủ 6 làn / 15 node** từ [AIM Roadmap Overview](https://aim-training-tan.vercel.app/roadmap/library/roadmap-overview) vào mã nguồn và bằng chứng kiểm chứng được trong repo `aim-sdlc-factory` (nhánh `feature/mini-video-factory`, đã hợp nhất `feature/module4-workflow-rag`).

## Ma trận 6 làn / 15 node

| Làn | Node | Checkpoint | Artifact chính trong repo | Lệnh xác minh | Trạng thái |
|---|---|---|---|---|---|
| `01 / Baseline` | `L2c Technical Baseline` | 3 checkpoint nền tảng | AI license, môi trường local, mentor 1:1 (tham chiếu ngoài GIF.NTG) | — | Xong trên trang AIM |
| `02 / Building blocks` | `1 · Prompting` | `P01–P03` | `submissions/p01/`, `p02/`, `p03/` | `python3 -m unittest discover -s submissions/p0{1,2,3}/tests` | Đạt (schema-valid 100%, holdout gain, 8/8 injection chặn) |
| `02 / Building blocks` | `2 · Skill` | `S01, S03–S07` | `skills/request-triage/`, `submissions/s01, s03..s07/`, `.github/workflows/skill-ci.yml` | `submissions/s0*/verify_*.py` + `skills/request-triage/tests` | Đạt (`PR #1` CI xanh) |
| `02 / Building blocks` | `3 · Tool Calling, MCP` | `T01–T03` | `mcp_server/` (Video Factory MCP v2.0), `agent/kanban_mcp_server.py` (Kanban MCP), `submissions/t01..t03/` | `python3 -m unittest discover -s mcp_server/tests -v` | Đạt (`6/6`, fail-closed, secret scrub, LoopGuard) |
| `03 / Agentic systems` | `4 · Agent` | `A01–A08` | `agent/loop.py`, `config.py`, `context.py`, `memory.py`, `hooks.py`, `subagents.py`, `tracing.py`, `submissions/a01..a08/` | `python3 -W error -m unittest discover -s agent/tests -v` | Đạt (`pass@3=1.0`, `pass^3=0.9`, 0 destructive ops) |
| `03 / Agentic systems` | `5 · Multi-agent` | `M01–M03` | `agent/multi_agent.py`, `submissions/m01..m03/` (3 worktree song song thật + review) | `python3 -W error -m unittest discover -s submissions/m01/tests -v` | Đạt (`25/25` contract & breaker tests) |
| `03 / Agentic systems` | `6 · Orchestrator` | `O01–O03` | `agent/orchestrator.py`, `submissions/o01..o03/` | `python3 -W error -m unittest discover -s agent/tests -v` | Đạt (router vs orchestrator, fault injection, breaker) |
| `04 / Production runtime` | `7 · Workflow` | `W01–W03` | `workflow_rag/workflows.py`, `submissions/w01..w03/`, Studio pipeline (`backend/app.py`, `render/gateway.py`) | `python3 -W error -m unittest discover -s workflow_rag/tests -v` + `tests/` | Đạt (chaining, parallel+eval, kill switch, SLO, runbook) |
| `04 / Production runtime` | `8 · Harness` | `H01–H02` | `workflow_rag/harness.py`, `submissions/h01..h02/`, `render/jobctl.py` + `render/gateway.py` | `python3 -W error -m unittest discover -s workflow_rag/tests -v` | Đạt (8-part anatomy, 3-level SkillHarness) |
| `05 / Grounding → L3a` | `9 · RAG` | `R01–R02` | `workflow_rag/rag.py`, `data/seed/adr/`, `submissions/r01..r02/` | `python3 -W error -m unittest discover -s workflow_rag/tests -v` | Đạt (18 câu: `recall@3=1.0`, `MRR=1.0`, `faithfulness=1.0`, `abstention=1.0`) |
| `05 / Grounding → L3a` | `L3a specialist` | Shipped GenAI solution | Video Factory Studio (`backend/`, `frontend/`, `render/`) + [`l3a-readiness.md`](l3a-readiness.md) + `GET /api/system/readiness` | `tests/test_gateway_l3a.py` + live check `:8090` | Đạt (owner, kill switch, rollback, SLO, runbook, tests) |
| `EX / All modules` | `End-to-end architecture` | 3 nhóm lớp | [`x3-architecture.md`](x3-architecture.md) | — | Đã chuẩn hoá |
| `EX / All modules` | `Choosing the right pattern` | Start simple | [`x2-pattern-chooser.md`](x2-pattern-chooser.md) | — | Đã chuẩn hoá |
| `EX / All modules` | `Evaluation gateway standard` | 6 control + retry table | [`x1-gateway-standard.md`](x1-gateway-standard.md) + [`render/gateway.py`](../../render/gateway.py) | `tests/test_gateway_l3a.py` | Đã cưỡng chế bằng code |
| `EX / All modules` | `Architect principles` | 6 nguyên tắc | [`architect-principles.md`](architect-principles.md) | — | Đã chuẩn hoá |

## Ghi chú trung thực về phạm vi
- **Bằng chứng Kanban (`agent/`, `workflow_rag/`, `submissions/a01..r02`, `submissions/t01..t03`)**: chạy hoàn toàn độc lập với snapshot nội bộ `agent/kanban_factory.py`, `agent/kanban_mcp_server.py`, `agent/kanban_schemas.py`, `agent/kanban_permissions.json` để không làm phình bề mặt quyền của `mcp_server/` (Mini Video Factory). Các tài liệu lịch sử đã nộp trong `submissions/t02`, `t03`, `a01` giữ nguyên nội dung gốc (mọi lệnh kiểm tra `T01` đã cập nhật sang `agent/kanban_schemas.py`).
- **Mock Project (`15/01`)**: xem [`../mock-project/brief.md`](../mock-project/brief.md) và [`../mock-project/demo-interview-guide.md`](../mock-project/demo-interview-guide.md).
- **Video Factory Studio (`backend/`, `frontend/`, `render/`)**: áp dụng pattern đơn giản hơn (deterministic pipeline + bounded AI calls + `render/gateway.py` với kill switch, `RunRetryBudget`, JSONL trace lọc secret và `/api/system/metrics`).
- **Hạng mục mở rộng chưa bật (không chặn L3a)**: `submissions/pe/` đang nằm trên nhánh riêng `feature/g1-prompt-engineering`; kiểm tra RAG trích nguồn trực tiếp cho kịch bản video khoa học là ứng viên cải tiến tiếp theo.
