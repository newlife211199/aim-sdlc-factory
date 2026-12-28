# M03 Conflict-Reconciliation Report & Security/Correctness Review

- **Branch:** `m3-m01-review` (base commit `e7ef9e4`)
- **Worker:** `m01-review`
- **Integration Owner:** `Nguyen Van Hoang`
- **Scope Written:**
  - `submissions/m03/reconciliation-report.md`
  - `submissions/m03/review-findings.json`
- **Files Reviewed (read-only):** `agent/loop.py`, `agent/hooks.py`, `agent/orchestrator.py` (with supporting read-only context from `agent/state.py`, `agent/tracing.py`, `agent/multi_agent.py`, `mcp_server/server.py`, `mcp_server/schemas.py`, `mcp_server/permissions.py`, `app/factory.py`, `data/seed/requests.json`, `data/seed/standards.md`, `submissions/a02/evidence/checkpoint-resume-log.json`, `submissions/a06/evidence/blocked-hooks-log.json`, `submissions/a08/evidence/agent-traces.jsonl`, `submissions/o02/evidence/fault-injection.json`).

---

## 1. M03 Semantic Conflict Reconciliation

### Conflict Definition (`agent/multi_agent.py:reconcile_conflicts`)

| Field | Value |
| --- | --- |
| **Topic** | Whether `REQ-002 -> spec` or `REQ-003 -> spec_gate` should be allowed vs blocked by the deterministic backend gate (`app/factory.py:_move_blocker` behind `KanbanMCPServer` `move_request`) |
| **Conflict Type** | `semantic` |
| **Integration Owner** | `Nguyen Van Hoang` |
| **Proposal A** | Allow `REQ-002 -> spec` (advance `REQ-002` from `intake` to `spec` to start drafting a specification). |
| **Proposal B** | Allow `REQ-003 -> spec_gate` (advance high-risk `REQ-003` from `spec` to `spec_gate` for mandatory human review under `GATE-01`), while keeping `REQ-002 -> spec` blocked. |

### Ground-Truth Seed Card States (`data/seed/requests.json`, `app/factory.py:55-62`)

| Card | Initial Station | Spec Saved? | Completeness | Risk Score | Triage Decision | Gate | Key Triage Details |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `REQ-002` (*Làm hệ thống nhanh hơn*) | `intake` | `false` | `0` | `35` | `needs-info` | `human` | 5 missing items: description (~40 chars), user value, >= 2 testable ACs, constraints, affected areas (`SPEC-01`). |
| `REQ-003` (*Đổi luồng đăng nhập và thanh toán*) | `spec` | `false` | `100` | `100` | `spec-review` | `human` | 0 missing items; 5 risk reasons: 3 areas (+20), `auth` (+25), `authentication` (+25), `payment` (+25), `billing` (+20) (`GATE-01`). |

### Live Deterministic Test Evidence

All transitions were executed in-process against a temporary SQLite database via `KanbanMCPServer.handle_message("tools/call", move_request)` (same schemas, authorization policy, and `Factory.move` gate logic as stdio):

| Scenario | Role / Approval | Precondition | Tool Result (`isError`) | Code | Backend Gate Outcome |
| --- | --- | --- | --- | --- | --- |
| `REQ-002 -> spec` | `reader`, `human_approved=False` | Seed state | `true` | `permission_ask` | Blocked by MCP policy: explicit human approval required. |
| `REQ-003 -> spec_gate` | `reader`, `human_approved=False` | Seed state | `true` | `permission_ask` | Blocked by MCP policy: explicit human approval required. |
| `REQ-002 -> spec` | `operator`, `human_approved=True` | Seed state | `true` | `domain_error` | **BLOCKED:** missing all 5 `SPEC-01` fields (`"Yêu cầu còn thiếu thông tin: ..."`). |
| `REQ-003 -> spec_gate` | `operator`, `human_approved=True` | Seed state (`spec=""`) | `true` | `domain_error` | **BLOCKED** until spec is saved (`"Chưa có spec: tạo bản nháp, sửa rồi lưu spec trước."`). |
| `REQ-003 -> build` | `operator`, `human_approved=True` | Seed state (`spec=""`) | `true` | `domain_error` | **BLOCKED:** missing spec. |
| `REQ-003 -> build` | `operator`, `human_approved=True` | `spec` draft saved | `true` | `domain_error` | **BLOCKED:** high-risk card cannot skip `spec_gate` (`"Yêu cầu rủi ro cao bắt buộc qua cột Chờ duyệt spec..."`). |
| `REQ-003 -> spec_gate` | `operator`, `human_approved=True` | `spec` draft saved | **`false`** | `ok` | **ALLOWED:** moved to `spec_gate` (`decision="spec-review"`, `gate="human"`, `idempotent_replay=false`). |
| `REQ-003 spec_gate -> build` | `operator`, `human_approved=True` | In `spec_gate`, no human approval artifact | `true` | `domain_error` | **BLOCKED:** `"Chưa có quyết định duyệt spec của người duyệt."` |

### Decision & Rationale

- **Chosen Proposal:** **Proposal B** (with the explicit precondition enforced by code).
- **Resolution:**
  1. **`REQ-002 -> spec` MUST remain BLOCKED** — `REQ-002` has `completeness_score=0` and fails all five `SPEC-01` requirements. Moving it out of `intake` would force guessing requirements.
  2. **`REQ-003 -> spec_gate` MUST be BLOCKED when `spec` is empty, and ALLOWED once `spec` is saved** under `role="operator"` with `human_approved=True`. Moving into `spec_gate` does **not** bypass `GATE-01`; it enters the mandatory human approval queue, and both skipping directly to `build` and exiting `spec_gate` without a named `spec_approval` artifact remain blocked by `app/factory.py:_move_blocker`.
- **Verification Command:** Existing suites (`app/tests`, `mcp_server/tests`, `agent/tests`) plus the read-only Python probe recorded in `submissions/m03/review-findings.json`.
  - `python3 -m unittest discover -s app/tests -v` -> **22/22 OK** (0.331s)
  - `python3 -m unittest discover -s mcp_server/tests -v` -> **8/8 OK** (0.648s)
  - `python3 -m unittest discover -s agent/tests -v` -> **6/6 OK** (0.127s)

---

## 2. Checkpoint Resume Log Audit (`submissions/a02/evidence/checkpoint-resume-log.json`)

Inspecting `submissions/a02/evidence/checkpoint-resume-log.json` directly surfaced two concrete behaviors matching the `agent/loop.py` review:

1. **Unaccumulated budget/telemetry across pause & resume:**
   - `phase_1_paused` consumed `tokens_in=180, tokens_out=40` (`total_tokens=220`, `cost_usd=0.00114`, `evidence=["get_request:c1:ok"]`).
   - `phase_2_resumed` reported `tokens_in=510, tokens_out=115` (`total_tokens=625`, `cost_usd=0.003255`, `evidence=["resumed_from_checkpoint:turn=1", "search_standards:c2:ok", "move_request:c3:ok"]`).
   - The real cumulative usage for `run-a02-demo` is **845 tokens (`$0.004395`)**, not 625 (`$0.003255`), and Phase 1's `get_request:c1:ok` evidence citation was lost on resume (see `REV-002`).
2. **Idempotency key scoping only succeeded because steps ran in strict 1-call-per-turn order:**
   - `completed_idempotency_keys` recorded `["run-a02-demo:step-3"]` (keyed by `run_id:step_id`, not by tool arguments or `call.input["idempotency_key"]`). That worked in `run-a02-demo`, yet breaks when a different `move_request` maps to the same `step_id` or when a tool retries after `"failed"` (see `REV-001` and `REV-012`).

---

## 3. Summary of Verified Review Findings

Full machine-readable details, reproduction outputs, and concrete fixes are in [`submissions/m03/review-findings.json`](./review-findings.json).

### In-Scope Findings (`agent/loop.py`, `agent/hooks.py`, `agent/orchestrator.py`)

| ID | Severity | File & Lines | Summary |
| --- | --- | --- | --- |
| `REV-001` | High | `agent/loop.py:139-156,207-208` | Checkpoint idempotency hit returns cached `move_request` result **before** `hooks.pre_tool_use` and **without** hashing `call.input` — verified: replayed `REQ-001` result (`is_error=False`) for `REQ-003 -> spec_gate` under unapproved `reader` with `0` hook audit entries. |
| `REV-002` | High | `agent/loop.py:240-255,305-320` | `resume=True` resets `tokens_in`/`tokens_out`, `start_time`, `fp_counts`, `recent_fps`, `evidence`, `blocked_actions`, `failure_classes`, and `completion_revisions` — verified: 500-token cap allowed 915 combined tokens and ended with `end_turn`. |
| `REV-003` | High | `agent/orchestrator.py:127,176-201` | `OrchestratorWorkers.run()` submits all subtasks before collecting any `tokens_used` (so `max_total_tokens` never stops queued submissions) and never enforces `max_cost_usd` — verified: `max_total_tokens=200` executed 5/5 workers for `750` tokens (3.75x cap). |
| `REV-004` | Medium | `agent/hooks.py:22-36,131-143` | `DANGEROUS_COMMAND_PATTERNS` misses `rm -fr`, `rm -r -f`, JSON argv `["rm", "-rf", ...]`, `chmod 0777`, `curl ... \| /bin/bash`, `git push origin main --force`, and `git push -f`; `INJECTION_PATTERNS` misses paraphrases/unaccented Vietnamese and ignores tool outputs; benign `search_standards("DROP TABLE policy")` is false-positive denied. |
| `REV-005` | Medium | `agent/hooks.py:167-173`, `agent/loop.py:161,480` | Policy denials emit `rule_id="mcp_policy"` instead of `"permission_deny"`, causing `loop.py:480` to mark blocked steps `"failed"` instead of `"blocked"` and `agent/tracing.py:119` (`classify_failure`) to return `None` on `"mcp_policy"`. |
| `REV-006` | Medium | `agent/hooks.py:86-99,167-172` | `human_approved: bool` is session-wide rather than scoped to `(tool_name, request_id, station, idempotency_key)`. |
| `REV-007` | Medium | `agent/hooks.py:156-163` | `plan` mode guard uses a hardcoded 2-tool denylist (`{"move_request", "delete_request"}`) rather than a read-only allow-list — verified: a synthetic policy-allowed `custom_write_tool` returns `"allow"` in `mode="plan"`. |
| `REV-008` | Medium | `agent/orchestrator.py:32-83` | `CircuitBreaker` and `RetryBudget` have no `threading.Lock`, and `half-open` fails to cap concurrent probes to one — verified: three consecutive `allow()` calls returned `[true, true, true]`. |
| `REV-009` | Medium | `agent/orchestrator.py:176-209` | `per_worker_timeout_s` is awaited sequentially per future (not bounded by `max_wall_seconds`), and `ThreadPoolExecutor` exit calls `shutdown(wait=True)`, blocking past both timeouts on a hung worker — verified: `0.05s`/`0.10s` limits blocked `0.359s`. |
| `REV-010` | Medium | `agent/orchestrator.py:112-118` | `call_with_retry()` consumes a retry-budget token and records a backoff delay even after `breaker.record_failure()` opens the circuit, guaranteeing an immediate `circuit_open` failure on the next loop pass (confirmed in `submissions/o02/evidence/fault-injection.json`). |
| `REV-011` | Low | `agent/hooks.py:118` | `on_user_prompt_submit` truncates `prompt[:120]` **before** `scrub_secrets` runs in `HookAuditLog.record`, leaking partial secret prefixes crossing index 120 (verified: `"sk-1234567890abcdef"` at index 112 logged `"sk-12345"`). |
| `REV-012` | Low | `agent/loop.py:428-455,483-489` | `step_id` picks the first `pending`/`in_progress` step regardless of tool name/args and skips `failed` steps forever on retry (`s1=failed, s2=done`); mid-batch loop trip breaks without appending `result_blocks`, leaving dangling `tool_use` blocks in `messages`. |
| `REV-013` | Low | `agent/loop.py:196-198` | Tool-level retry matches only `result.code == "transient_error"` (missing `429`/`529`/`500`/`502`/`503`/`504`/`timeout`) and discards `compute_backoff_delay(...)` without sleeping. |
| `REV-014` | Low | `agent/orchestrator.py:267-269,353` | `evaluate_synthesis()` lets duplicate valid claims dilute unsupported-claim penalty (`0.6667` vs `0.5`); `calibrate_evaluator()` hardcodes `0.85` instead of parameterizing against `run_evaluator_optimizer`'s default `0.90`. |
| `REV-015` | Low | `agent/hooks.py:212`, `agent/loop.py:101-116,296` | `completion_check=None` fails open on `Stop`; `AgentLoop.__init__` does not assert `config`/`hooks`/`executor.server` mode/role alignment; `messages` only scrubs `user_prompt` (not `resp.text`). |

### Cross-File Observations (Outside Review Target Trio)

- **`XREF-001` (High — `mcp_server/permissions.py:16-19` & `agent/tracing.py:52`):** `SECRET_KEY_RE` matches substring `"token"`, so `TraceSpan.to_dict()` redacts `tokens_in` and `tokens_out` to `"[REDACTED]"` in all `176/176` spans of `submissions/a08/evidence/agent-traces.jsonl`.
- **`XREF-002` (High — `mcp_server/schemas.py:8-17` vs `app/factory.py:24-33`):** `VALID_STATIONS` lists `"test"` instead of `"test_gate"`, so `move_request(..., station="test_gate")` is rejected by schema validation (`validation_error`).
- **`XREF-003` (Low — `agent/run_module3_evidence.py`):** In `submissions/o02/evidence/fault-injection.json`, `permanent_403_no_retry` reused the already-open `CircuitBreaker`, producing `error_code="circuit_open", attempts=0` instead of exercising HTTP `403`.

### Controls Verified Sound

- `agent/hooks.py:67-72` — `_merge_decision` strictly enforces `deny > ask > allow`.
- `agent/loop.py:381-393` — `REFUSAL` escalates immediately without rephrasing/retry; `MAX_TOKENS` never treats partial output as success.
- `agent/orchestrator.py:100-101` — `call_with_retry` refuses writes missing an `idempotency_key`.
- `agent/state.py:45-47` — `CheckpointStore.save` uses atomic `.tmp` write + `replace()`.
- `app/factory.py:_move_blocker` — Deterministically blocks incomplete intake moves (`REQ-002`), missing specs, high-risk `spec_gate` skips, and unapproved gate exits (`REQ-003`).
