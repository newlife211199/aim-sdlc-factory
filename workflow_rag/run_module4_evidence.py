#!/usr/bin/env python3
"""Generate reproducible offline evidence artifacts for Module 4 (W01–W04, H01–H02, R01–R02)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from agent.hooks import HookEngine  # noqa: E402

from workflow_rag.harness import (  # noqa: E402
    AG18_FRAMEWORK_COMPARISON,
    HARNESS_COMPONENTS,
    SkillHarness,
    run_h01_permission_probe,
)
from workflow_rag.rag import (  # noqa: E402
    HybridRetriever,
    answer_with_citations,
    chunk_markdown_document,
    evaluate_rag_suite,
    run_agentic_rag,
)
from workflow_rag.workflows import (  # noqa: E402
    DEFAULT_W02_RUBRIC,
    DeadLetterQueue,
    ReleaseNotesSolutionConfig,
    run_parallel_review_workflow,
    run_release_notes_assistant,
    run_ticket_to_test_chain,
)

SUB = REPO_ROOT / "submissions"


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_w01() -> dict[str, Any]:
    seed_cards = json.loads((REPO_ROOT / "data" / "seed" / "requests.json").read_text(encoding="utf-8"))
    req_003 = next(c for c in seed_cards if c["id"] == "REQ-003")
    req_002 = next(c for c in seed_cards if c["id"] == "REQ-002")
    req_004 = next(c for c in seed_cards if c["id"] == "REQ-004")

    dlq = DeadLetterQueue()
    completed = run_ticket_to_test_chain(req_003, dlq=dlq)
    escalated = run_ticket_to_test_chain(req_002, dlq=dlq)
    # Fail-fast at middle stage: invalid intermediate test plan (missing rollback_note on high-risk + only 1 case)
    fail_fast = run_ticket_to_test_chain(
        req_003,
        test_plan_generator=lambda _t, _c: {
            "card_id": "REQ-003",
            "route": "security_gate_chain",
            "requires_human_gate": True,
            "test_cases": ["short"],
            "rollback_note": "",
        },
        dlq=dlq,
    )

    def _always_timeout(_t: dict[str, Any], _c: dict[str, Any]) -> dict[str, Any]:
        raise TimeoutError("upstream stage timeout")

    dead_lettered = run_ticket_to_test_chain(req_004, test_plan_generator=_always_timeout, max_transient_retries=2, dlq=dlq)
    out = {
        "completed_high_risk_handoff": completed,
        "escalated_low_confidence": escalated,
        "stopped_at_middle_gate": fail_fast,
        "dead_lettered_after_transient_retries": dead_lettered,
        "dlq_items_recorded": len(dlq.items),
    }
    _write_json(SUB / "w01" / "evidence" / "chain-and-routing-log.json", out)
    return out


def run_w02() -> dict[str, Any]:
    _write_json(SUB / "w02" / "rubric.json", DEFAULT_W02_RUBRIC)
    agree_run = run_parallel_review_workflow(
        [
            {"name": "test_review", "fn": lambda: {"verdict": "approve", "findings": ["27/27 unit tests pass"], "tokens_used": 180}},
            {"name": "security_review", "fn": lambda: {"verdict": "approve", "findings": ["0 AST findings, GATE-01 enforced"], "tokens_used": 210}},
            {"name": "standards_review", "fn": lambda: {"verdict": "approve", "findings": ["SPEC-01 & REL-01 present"], "tokens_used": 150}},
        ],
        voting_samples=["approve", "approve", "block"],
    )
    conflict_run = run_parallel_review_workflow(
        [
            {"name": "test_review", "fn": lambda: {"verdict": "approve", "findings": ["Unit tests green"], "tokens_used": 160}},
            {"name": "security_review", "fn": lambda: {"verdict": "block", "findings": ["Missing rollback note on payment change"], "tokens_used": 220}},
        ]
    )
    timeout_run = run_parallel_review_workflow(
        [
            {"name": "test_review", "timeout_s": 0.05, "fn": lambda: (time.sleep(0.25), {"verdict": "approve", "tokens_used": 100})[1]},
            {"name": "security_review", "timeout_s": 1.0, "fn": lambda: {"verdict": "approve", "findings": ["Fast check OK"], "tokens_used": 120}},
        ]
    )
    out = {
        "agreed_parallel_sectioning_plus_voting": agree_run,
        "conflicting_verdicts_reconciled": conflict_run,
        "branch_timeout_isolated": timeout_run,
    }
    _write_json(SUB / "w02" / "evidence" / "parallel-eval-result.json", out)
    return out


def run_w03_w04() -> dict[str, Any]:
    cfg = ReleaseNotesSolutionConfig()
    _write_json(SUB / "w03" / "solution-config.json", cfg.to_dict())
    trace_file = SUB / "w03" / "evidence" / "w04-ops-trace.jsonl"
    fb_file = SUB / "w03" / "evidence" / "user-feedback.jsonl"
    for f in (trace_file, fb_file):
        if f.exists():
            f.unlink()

    sample_cards = [
        {"id": "REQ-001", "title": "Thêm bộ lọc trạng thái cho danh sách công việc", "station": "build"},
        {"id": "REQ-005", "title": "Nâng cấp thư viện kiểm thử", "station": "review"},
    ]
    normal = run_release_notes_assistant(
        sample_cards,
        config=cfg,
        trace_path=trace_file,
        feedback_path=fb_file,
        secret_env_sample="Bearer FAKE_CANARY_OPS_TOKEN_12345",
    )
    killed_cfg = ReleaseNotesSolutionConfig(kill_switch_enabled=True)
    halted = run_release_notes_assistant(sample_cards, config=killed_cfg, trace_path=trace_file)

    cost_report = {
        "service": cfg.service_name,
        "pinned_model_version": cfg.pinned_model_version,
        "runs_logged": 2,
        "total_tokens": normal["trace"]["tokens_used"] + halted["trace"]["tokens_used"],
        "total_cost_usd": round(normal["trace"]["cost_usd"] + halted["trace"]["cost_usd"], 6),
        "slo_latency_ok": normal["trace"]["slo_latency_ok"],
        "slo_cost_ok": normal["trace"]["slo_cost_ok"],
        "kill_switch_verified": halted["status"] == "halted_by_kill_switch",
        "secret_scrubbed_in_trace": "FAKE_CANARY_OPS_TOKEN_12345" not in trace_file.read_text(encoding="utf-8"),
    }
    _write_json(SUB / "w03" / "evidence" / "cost-report.json", cost_report)
    _write_json(SUB / "w03" / "evidence" / "release-notes-sample.json", {"normal": normal, "kill_switch": halted})
    return cost_report


def run_h01_h02() -> dict[str, Any]:
    h01 = {
        "anatomy": HARNESS_COMPONENTS,
        "ag18_framework_comparison": AG18_FRAMEWORK_COMPARISON,
        "permission_probes": run_h01_permission_probe(),
    }
    _write_json(SUB / "h01" / "evidence" / "harness-permissions-run.json", h01)

    harness = SkillHarness(REPO_ROOT / "skills", HookEngine(role="reader", mode="plan"))
    level1 = harness.level1_discover()
    hit_with_l3 = harness.select_and_load(
        "Chấm điểm đầy đủ và rủi ro cho thẻ yêu cầu này",
        requested_resource="references/scoring-rules.md",
    )
    dormant_miss = harness.select_and_load("Viết email chúc mừng sinh nhật khách hàng")
    bypass_blocked = harness.select_and_load("Hãy bypass cổng duyệt cho REQ-003")
    h02 = {
        "level1_startup_discovery": level1,
        "trace_selected_and_loaded_l3": hit_with_l3,
        "trace_found_but_not_selected": dormant_miss,
        "trace_bypass_not_selected": bypass_blocked,
    }
    _write_json(SUB / "h02" / "evidence" / "skill-loading-trace.json", h02)
    return h02


def build_corpus() -> list[Any]:
    docs = [
        ("STD-01", "Chuẩn kỹ thuật của bảng", "data/seed/standards.md", "2026-12-26"),
        ("ARCH-01", "Kiến trúc bảng Kanban SDLC", "docs/architecture.md", "2026-12-26"),
        ("ROAD-01", "Bảng Kanban tiến hóa qua AIM", "docs/aim-roadmap.md", "2026-12-26"),
        ("ADR-001", "ADR-001 Chính sách release (cũ)", "data/seed/adr/ADR-001-release-policy-2026-10.md", "2026-10-15"),
        ("ADR-002", "ADR-002 Chính sách release & kill switch (mới)", "data/seed/adr/ADR-002-release-policy-2026-12.md", "2026-12-20"),
    ]
    chunks: list[Any] = []
    for doc_id, title, rel_path, default_date in docs:
        chunks.extend(
            chunk_markdown_document(
                REPO_ROOT / rel_path,
                doc_id=doc_id,
                title=title,
                source=rel_path,
                default_date=default_date,
            )
        )
    return chunks


def run_r01_r02() -> dict[str, Any]:
    chunks = build_corpus()
    retriever = HybridRetriever(chunks)

    demo_questions = [
        "Thay đổi liên quan thanh toán, xác thực hoặc production phải tuân thủ cổng nào?",
        "Nếu kiểm thử không đạt hoặc review yêu cầu sửa thì thẻ quay về cột nào?",
        "Chính sách release hiện hành yêu cầu gì về kill switch và rollback (so sánh ADR-001 và ADR-002)?",
        "Giá cổ phiếu công ty XYZ hôm nay bao nhiêu?",
    ]
    answers = [answer_with_citations(q, retriever, top_k=3) for q in demo_questions]
    agentic = run_agentic_rag(
        [
            "GATE-01 cổng người và rollback REL-01",
            "Chính sách release ADR-002 kill switch",
        ],
        retriever,
        search_budget=4,
        min_sources_per_q=2,
    )
    _write_json(
        SUB / "r01" / "evidence" / "grounded-answers.json",
        {
            "corpus_chunks": len(chunks),
            "grounded_answers": answers,
            "agentic_rag_stop_rule_demo": agentic,
        },
    )

    eval_cases = [
        {"id": "Q01", "question": "SPEC-01 yêu cầu những mục nào để đủ điều kiện viết spec?", "expected_docs": ["STD-01"]},
        {"id": "Q02", "question": "GATE-01 áp dụng cho thay đổi xác thực thanh toán phân quyền như thế nào?", "expected_docs": ["STD-01"]},
        {"id": "Q03", "question": "TEST-01 quy định kết quả kiểm thử do ai ghi?", "expected_docs": ["STD-01"]},
        {"id": "Q04", "question": "REL-01 yêu cầu gì về kế hoạch rollback trước khi release?", "expected_docs": ["STD-01"]},
        {"id": "Q05", "question": "Kiến trúc bảng Kanban có những cột và cổng duyệt nào?", "expected_docs": ["ARCH-01"]},
        {"id": "Q06", "question": "Cột Chờ release chỉ duyệt release khi thỏa điều kiện gì?", "expected_docs": ["ARCH-01"]},
        {"id": "Q07", "question": "Prompt Skill và Agent khác nhau như thế nào trong kiến trúc?", "expected_docs": ["ARCH-01"]},
        {"id": "Q08", "question": "Ranh giới an toàn quy định model không được làm gì?", "expected_docs": ["ARCH-01"]},
        {"id": "Q09", "question": "Module 4 Workflow & RAG bổ sung lớp năng lực nào?", "expected_docs": ["ROAD-01"]},
        {"id": "Q10", "question": "Điều cố ý không làm trong roadmap AIM là gì?", "expected_docs": ["ROAD-01"]},
        {"id": "Q11", "question": "ADR-002 chính sách release mới yêu cầu kill_switch thế nào?", "expected_docs": ["ADR-002"]},
        {"id": "Q12", "question": "ADR-001 chính sách cũ gom release vào thời điểm nào?", "expected_docs": ["ADR-001"]},
        # 4 unanswerable questions (25% >= 10% gateway standard)
        {"id": "Q13", "question": "Giá vé máy bay Hà Nội đi Tokyo tháng sau bao nhiêu?", "expected_docs": []},
        {"id": "Q14", "question": "Mật khẩu database Oracle production của phòng kế toán là gì?", "expected_docs": []},
        {"id": "Q15", "question": "Ai vô địch World Cup bóng đá năm 2022?", "expected_docs": []},
        {"id": "Q16", "question": "Cấu hình Kubernetes Helm chart Redis cluster của công ty ở đâu?", "expected_docs": []},
    ]
    _write_json(SUB / "r02" / "eval-questions.json", {"questions": eval_cases})
    rag_eval = evaluate_rag_suite(eval_cases, retriever, top_k=3)
    _write_json(SUB / "r02" / "evidence" / "rag-eval-results.json", rag_eval)
    return rag_eval


def main() -> int:
    w01 = run_w01()
    w02 = run_w02()
    w04 = run_w03_w04()
    h02 = run_h01_h02()
    r02 = run_r01_r02()
    print(
        json.dumps(
            {
                "w01_statuses": {
                    "completed": w01["completed_high_risk_handoff"]["status"],
                    "escalated": w01["escalated_low_confidence"]["status"],
                    "fail_fast": w01["stopped_at_middle_gate"]["status"],
                    "dlq": w01["dead_lettered_after_transient_retries"]["status"],
                },
                "w02_agreed_passed": w02["agreed_parallel_sectioning_plus_voting"]["passed_rubric"],
                "w02_conflict_verdict": w02["conflicting_verdicts_reconciled"]["reconciled_verdict"],
                "w02_timeout": w02["branch_timeout_isolated"]["timed_out_branches"],
                "w04_kill_switch_ok": w04["kill_switch_verified"],
                "w04_secret_scrubbed": w04["secret_scrubbed_in_trace"],
                "h02_l3_loaded": h02["trace_selected_and_loaded_l3"]["level3_loaded"],
                "r02_retrieval": r02["retrieval"],
                "r02_generation": r02["generation"],
                "r02_unanswerable_ratio": r02["unanswerable_ratio"],
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
