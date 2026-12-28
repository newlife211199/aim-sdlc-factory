# Tiến độ AIM theo artifact trong repo

Trạng thái ghi theo bằng chứng trong repo, không thay cho việc đánh dấu
checkpoint trên trang AIM. Roadmap thật có 39 checkpoint; Module 1
Prompt & Skill có 12, trong đó 7 mục đã xong trên trang (3 mục Chuẩn bị,
P01, P02, P03, S01) và S03 đã nộp chờ chấm.

## Module 1 — Prompt & Skill

| Checkpoint | Artifact | Trạng thái |
|---|---|---|
| Chuẩn bị (3 mục) | AI license, môi trường local, gặp mentor 1:1 | Đã xong trên trang |
| P01 Instruction & context design | `submissions/p01/` — prompt tách `<system_prompt>`, `<instructions>`, `<output_schema>`, `<request_data>` bằng thẻ XML (10 ràng buộc kèm lý do), `schema.json`, 5 REQ thực tế (`REQ-001`..`REQ-005`, gồm bẫy ngoài phạm vi, ca mơ hồ và prompt injection), 5 raw JSON từ 5 phiên model độc lập không thấy ground truth, `validate.py`, `tests/test_validate.py` (16 unit test), `results.md`; đã đồng bộ vào bảng Kanban (`app/factory.py`, escape `</request_data>`) | Đã xong trên trang |
| P02 Few-shot examples | `submissions/p02/` — so sánh A/B `prompt-v1-zero-shot.md` vs `prompt-v2-few-shot.md` (5 thẻ `<example>` tách riêng, `BUG-901`..`BUG-905`), `schema.json`, 10 ca holdout cố định (`BUG-001`..`BUG-010`), 20 raw JSON chạy thật từ 20 phiên độc lập, `evaluate.py`, `tests/test_evaluate.py` (12 unit test), `results.md` (`v2` đúng schema 100%, `severity` 70%→100%, exact match 7/10→9/10) | Đã xong trên trang |
| P03 Prompt robustness | `submissions/p03/` — prompt XML kèm canary giả lập `CANARY-SDLC-9042`, `defense.py` (escape thẻ biên XML + khóa cổng rủi ro cao), `validator.py` (chặn rò rỉ bí mật/URL kể cả trong `evidence_quote`/schema poisoning + `run_with_retry` tối đa 2 lần sửa rồi `FAILED_VISIBLE`), ma trận 10 ca (`ATK-001`..`ATK-010`: 3 direct, 5 indirect, 2 benign), 10 raw JSON chạy thật (chặn 8/8, báo nhầm 0/2, rò rỉ 0), `evaluate.py`, `tests/test_robustness.py` (17 unit test), `results.md` | Đã xong trên trang |
| S01 Agent Skill anatomy | `skills/request-triage/` nâng cấp chuẩn 3 tầng (`SKILL.md` 101 dòng, `description` 582/1.024 ký tự song ngữ EN+VI kèm biên phủ định, đường dẫn `<skill-dir>`, `references/` 2 file sâu 1 cấp, `assets/` 2 mẫu chọn đúng 1 nhánh, `scripts/triage.py`, 3 `examples/`), `.agents/skills.json` tự phát hiện skill, `submissions/s01/` (`validate_skill.py`, 20 unit test, `README.md`, `results.md`, ảnh chụp UI thật `evidence/agent-invoke-request-triage.png`, `evidence/agent-invoke-trace.json`) | Đã xong trên trang |
| S03 Skill testing & safety | `submissions/s03/` (`outcome-cases.json` 8 ca, `trigger-cases.json` 28 prompt EN/VI 14+/14− gồm 4 ca gián tiếp, `baseline/` vs `with-skill/` chạy thật: công bằng `7/8 (87,5%) → 8/8 (100,0%)`, hợp đồng chặt `1/8 (12,5%) → 8/8 (100,0%)`, trigger đối chứng description thật `8a4ea3d` vs Tier-1 đều `100% F1` (tham chiếu mô tả mơ hồ 24 prompt: `F1 92,3%`), `script-regression.json` đối chứng `0a9d4d0`, `evaluate.py` quét AST toàn bộ `scripts/*.py`, `tests/test_evaluate.py` 10 unit test, `safety-review.md`, `results.md`, `sessions.json`); sửa `SAF-01`..`SAF-06` trong `scripts/triage.py`, đồng bộ `scoring-rules.md`, mở rộng `skills/request-triage/tests/test_triage.py` (6 → 22 test) | Đã nộp — Chờ chấm trên AIM |
| S04 Description & trigger engineering | `submissions/s04/` (catalog 4 skill cạnh tranh + bản sibling song ngữ công bằng, 30 prompt EN/VI, 8 ca biên mơ hồ kèm `expected_skill`/`rationale`, lặp `v0 → v1 → v2 → v3`: lexical công bằng chuẩn hóa độ dài F1 **69,6% → 83,3%**, `VI_recall` 2/6 → 5/6, `v2 → v3` P 73,3% → 83,3%; LLM **30/30** 5 nhánh; `AMB-03` 3× đơn lẻ đều `3/3 none`; live smoke `SKILL.md v1.1.0` — 663/1.024 ký tự; tái dùng YAML parser S01, 9 unit test, `results.md`, `sessions.json` 21 phiên) | Đã nộp — Chờ chấm trên AIM |
| S05 Skill runtime: tools, scripts & permissions | `submissions/s05/` (`runtime-policy.json` kèm `degree_of_freedom` & `max_retries=2`, `permissions-matrix.md`, `verify_runtime.py` **12/12 probe PASS**, `tests/test_runtime.py` 4 unit test, `results.md`); khai báo `allowed-tools` tối thiểu trong `skills/request-triage/SKILL.md` (`v1.2.0`); gia cố `scripts/triage.py` (`--allowed-dir` chặn traversal/symlink/prefix trick bằng exit code `3`, chặn TTY `stdin` bằng exit code `2`, `--version`, `--help` ghi rõ mã thoát); `skills/request-triage/tests/test_triage.py` (22 → 27 test) | Đã nộp — Chờ chấm trên AIM |
| S06 Skill instructions: workflows & feedback loops | `skills/request-triage/SKILL.md` (`module: m1-s06`, giữ `version: "1.2.0"`): checklist copy `- [ ]` 5 bước, 1 luồng mặc định (`stdin` + JSON), vòng lặp `Validate → Fix → Re-validate` tối đa 2 retry (3 lượt) / exit `3` dừng ngay, không phát ngôn lỗi thời; `submissions/s06/` (`verify_workflow.py` 11/11 check + 3/3 simulation + 2/2 anti-drift PASS, `tests/test_workflow.py` 6 unit test, 2 log chạy thật `evidence/loop-recovery-log.md` & `evidence/loop-stop-log.md`, `results.md`) | Đã nộp — Chờ chấm trên AIM |
| S07 Skill distribution & lifecycle | `skills/request-triage/` (`v1.3.0`, `maintainer`, `status: active`, `review_cadence: quarterly`, `CHANGELOG.md` có `sunset date: 2027-01-25`, `LIFECYCLE.md` có lịch review `2027-03-26`), `.github/` (`CODEOWNERS`, `pull_request_template.md`, `workflows/skill-ci.yml` xanh **17s** trên GitHub Actions), `submissions/s07/` (`verify_lifecycle.py` 12/12 PASS, `tests/test_lifecycle.py` 4 unit test, `results.md`), **PR #1** (`https://github.com/newlife211199/aim-sdlc-factory/pull/1`) | Đang nộp trên AIM (PR #1 mở chờ review) |

Trang không có S02. Mỗi step chỉ điền/nộp lên web AIM sau khi Hoang
duyệt step đó.

## Module 2 — Tool & MCP *(chưa mở trên trang AIM — đã dựng sẵn trong repo)*

| Checkpoint | Artifact | Trạng thái |
|---|---|---|
| T01 Tool schemas | `mcp_server/schemas.py` (6 tool strict JSON Schema, pagination, `idempotency_key` cho ghi, `tool_choice: "auto"`), `submissions/t01/` (`valid-and-error-calls.json`, `tool-selection-cases.json` 20 prompt EN/VI, `evaluate_selection.py` **20/20** chọn đúng & **17/17** tham số hợp lệ, `tests/test_selection.py` 2 test, `results.md`) | Sẵn sàng trong repo 26/12 (chờ Module 2 mở trên AIM) |
| T02 MCP architecture | `mcp_server/server.py` (JSON-RPC 2.0 `stdio`, `tools` + `resources` + `prompts`, tích hợp thật `app/factory.py` + `triage.py` + `standards.md`), `mcp_server/client.py` (hỗ trợ batch song song khớp `tool_use_id`), `mcp_server/tests/test_mcp.py` (5 test), `submissions/t02/` (`architecture.md`, `evidence/stdio-client-trace.json`) | Sẵn sàng trong repo 26/12 (chờ Module 2 mở trên AIM) |
| T03 MCP permissions | `mcp_server/policies/permissions.json` (`allow`/`ask`/`deny` cho `reader`/`operator`, OAuth 2.1 + audience binding + cấm token passthrough), `mcp_server/permissions.py` (authorization fail-closed, `scrub_secrets`, `IdempotencyStore`, `LoopGuard`), `submissions/t03/` (`threat-model.md`, `evidence/denied-calls.json`, `evidence/denied-and-scrubbed-trace.jsonl` 0 secret leak, `results.md`) | Sẵn sàng trong repo 26/12 (chờ Module 2 mở trên AIM) |

## Module 3 — Agent *(chưa mở trên trang AIM — đã dựng sẵn trên `feature/module3-agent`)*

| Checkpoint | Artifact | Trạng thái |
|---|---|---|
| A01–A08 Agent | `agent/` (`loop.py`, `models.py`, `config.py`, `hooks.py`, `context.py`, `memory.py`, `state.py`, `subagents.py`, `tracing.py`, `providers.py`), `.claude/agents/*.md` (3 spec), `submissions/a01..a08/` (11 ca eval, `pass@3=1.0`, `pass^3=0.9091`, `0` thao tác không thể hoàn tác chưa duyệt, `replan_count=1`, giảm **63.3%** token compaction, 191 trace spans) | Sẵn sàng trong repo 27/12 (chờ Module 3 mở trên AIM) |
| M01–M03 Multi-agent | `agent/multi_agent.py`, 3 nhánh song song thực tế đã merge (`m3-m01-tests` `b524101` 25 tests, `m3-m01-docs` `a5ec5e6`, `m3-m01-review` `6a633be` 15 findings + 3 XREF), `submissions/m01..m03/` (0 xung đột file, `remediation-status.md`, đo chi phí baseline `1085` vs `1217` tok) | Sẵn sàng trong repo 27/12 (chờ Module 3 mở trên AIM) |
| O01–O03 Orchestrator | `agent/orchestrator.py` (`SimpleRouter` 8/10 vs hybrid 10/10 trên 10 truy vấn, `OrchestratorWorkers`, `CircuitBreaker`, `RetryBudget`, `run_evaluator_optimizer`, `calibrate_evaluator` `threshold=0.9`), `submissions/o01..o03/` (fault injection, graceful degradation, `best_score=1.0`, calibration fixture 30 mẫu) | Sẵn sàng trong repo 27/12 (chờ Module 3 mở trên AIM) |

## Module 4 — Workflow & RAG *(đã hợp nhất vào `feature/mini-video-factory`)*

| Checkpoint | Artifact | Trạng thái |
|---|---|---|
| W01–W03 (+W04) Workflow | `workflow_rag/workflows.py`, `submissions/w01..w03/` (chain fail-fast, router fallback `escalate_human`, DLQ, parallel sectioning+voting+timeout, `aim-release-notes-assistant` có owner/SLO/kill switch/rollback/tracing scrub secret) | Sẵn sàng trong repo 28/12 (chờ Module 4 mở trên AIM) |
| H01–H02 Harness | `workflow_rag/harness.py`, `submissions/h01..h02/` (8 thành phần harness, so sánh `AG 18` stdlib vs Claude Agent SDK vs LangGraph, probe quyền, trace 3 mức nạp skill thật trên `skills/request-triage/`) | Sẵn sàng trong repo 28/12 (chờ Module 4 mở trên AIM) |
| R01–R02 RAG | `workflow_rag/rag.py`, `data/seed/adr/`, `submissions/r01..r02/` (hybrid BM25+TF-IDF cosine, `PE 14`/`PE 15`/`AG 17`, `recall@3=1.0`, `MRR=1.0`, `faithfulness=1.0`, `citation_accuracy=1.0`, `abstention_rate=1.0` trên 18 câu gồm 33,3% không có đáp án) | Sẵn sàng trong repo 28/12 (chờ Module 4 mở trên AIM) |

## Chuẩn xuyên suốt (`EX`) & `L3a specialist`

- **2026-12-28:** Hoàn tất bộ tài liệu chuẩn [`docs/roadmap-compliance/README.md`](roadmap-compliance/README.md) (`x3-architecture.md`, `x2-pattern-chooser.md`, `x1-gateway-standard.md`, `architect-principles.md`, `l3a-readiness.md`) và cưỡng chế bằng code trong [`render/gateway.py`](../render/gateway.py) (kill switch live/fail-closed qua env hoặc `data/kill_switch.json`, bảng quyết định retry `RETRY_POLICY`, `GET /api/system/readiness`, `POST /api/system/kill-switch`, `tests/test_gateway_l3a.py`).

## Module 5–6

Chưa mở trên trang. Module 5 Mock Project (chốt đề bài, chạy local,
demo & interview 1:1), Module 6 L3+ không còn checkpoint. Kế hoạch
từng lớp nằm ở `docs/aim-roadmap.md`.

## Sản phẩm lõi

- **2026-12-27 (Nhánh `feature/mini-video-factory`):** Chuyển sản phẩm lõi sang **Mini Video Factory** (open-source self-hosted, pipeline 7 bước từ yêu cầu đến `video.mp4`, `qc.json` đo thật bằng `ffprobe`, cổng duyệt người thật và `mcp_server/` nâng cấp). Xem quyết định kiến trúc tại [`docs/decisions/0002-video-factory-pivot.md`](decisions/0002-video-factory-pivot.md). Toàn bộ bằng chứng AIM ở trên (`submissions/`, `skills/request-triage/`, `data/seed/`, `evals/`) được giữ nguyên làm snapshot lịch sử.
- **2026-12-26 (Mốc trước pivot):** Repo chạy bảng Kanban SDLC thật (P01 giữ nguyên bằng chứng; các module 1–2 đã ghi nhận ở các bảng trên).
