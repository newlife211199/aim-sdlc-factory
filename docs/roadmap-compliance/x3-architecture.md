# EX · `x3` — End-to-End Architecture (3 Categories)

Repo `aim-sdlc-factory` tuân thủ đúng nguyên tắc của `roadmap-overview`: **không phải một pipeline 9 bước nối tiếp**, mà tổ chức thành **3 nhóm năng lực độc lập** được phối hợp tuỳ theo bài toán:

1. **Building blocks** (Khối cơ bản): `Prompting` · `Skill` · `Tool Calling / MCP` · `RAG`
2. **Runtime patterns** (Mẫu điều phối): `Agent` · `Multi-agent` · `Orchestrator` · `Workflow`
3. **Infrastructure** (Hạ tầng bao quanh mọi pattern): `Harness` (loop controller, tool executor, context manager, skill loader, permissions & hooks, limits, state & memory, tracer)

```mermaid
flowchart TB
  subgraph INFRA["3 · Infrastructure — Harness (bọc quanh mọi pattern)"]
    direction LR
    H1["workflow_rag/harness.py (SkillHarness 3-level)"]
    H2["render/jobctl.py + render/gateway.py (Kill switch · Limits · Retry policy)"]
    H3["agent/hooks.py + agent/tracing.py (deny>ask>allow · JSONL trace)"]
  end

  subgraph BLOCKS["1 · Building Blocks"]
    P["1 Prompting (P01–P03, XML boundaries, validator)"]
    S["2 Skill (skills/request-triage/, SKILL.md v1.3.0)"]
    T["3 Tool/MCP (mcp_server/ Video Factory · agent/kanban_mcp_server.py)"]
    R["9 RAG (workflow_rag/rag.py · hybrid BM25+TF-IDF · cite/abstain)"]
  end

  subgraph PATTERNS["2 · Runtime Patterns"]
    W["7 Workflow — Video Factory Studio (deterministic 6-step + QC + human approve)"]
    A["4 Agent — Bounded Loop (agent/loop.py, plan/execute)"]
    M["5 Multi-agent — Parallel isolated (agent/multi_agent.py)"]
    O["6 Orchestrator — Router/Workers/Breaker (agent/orchestrator.py)"]
  end

  BLOCKS --> PATTERNS
  INFRA -. "wraps & enforces in code" .-> PATTERNS
```

## Ánh xạ hai sản phẩm trong cùng repo

| Thành phần | Video Factory Studio (sản phẩm người dùng chạy) | AIM SDLC Kanban (bộ tham chiếu Modules 1–4) |
|---|---|---|
| **Building blocks dùng thật** | Prompting (kịch bản & phác hình có cấu trúc), Tool/MCP (`mcp_server/` 6 tool strict schema) | Prompting (`P01–P03`), Skill (`request-triage`), MCP (`agent/kanban_mcp_server.py`), RAG (`workflow_rag/rag.py` trên ADR) |
| **Runtime pattern chọn dùng** | **Workflow xác định** (`Kịch bản → Phác hình → Giọng TTS → Dựng MP4 → Trộn nhạc → QC → Duyệt người`) | `Agent` (`A01–A08`), `Multi-agent` (`M01–M03`), `Orchestrator` (`O01–O03`), `Workflow` (`W01–W03`) |
| **Harness / Runtime** | `backend/app.py` (FastAPI + SQLite + `MUSIC_LOCK`), `render/jobctl.py` (process cancel/tree kill), `render/gateway.py` (kill switch, retry table, SLOs, readiness) | `workflow_rag/harness.py`, `agent/hooks.py`, `agent/state.py`, `agent/tracing.py`, `mcp_server/permissions.py` |
| **Cổng người duyệt (HITL)** | `Hẹn đăng` / `Đăng ngay` / `Tạo lại giọng` / `Xoá` — không tự động đăng nếu người chưa bấm | `spec_gate`, `test_gate`, `release_gate`, `delete_request` bị `deny` mặc định |
