from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "mcp_server"))

from agent.hooks import HookEngine  # noqa: E402

from workflow_rag.harness import (  # noqa: E402
    AG18_FRAMEWORK_COMPARISON,
    SkillHarness,
    run_h01_permission_probe,
)
from workflow_rag.rag import (  # noqa: E402
    EXACT_NOT_FOUND,
    HybridRetriever,
    answer_with_citations,
    build_pe15_rag_prompt,
    chunk_markdown_document,
    evaluate_rag_suite,
    run_agentic_rag,
)
from workflow_rag.run_module4_evidence import build_corpus  # noqa: E402
from workflow_rag.workflows import (  # noqa: E402
    DeadLetterQueue,
    ReleaseNotesSolutionConfig,
    run_parallel_review_workflow,
    run_release_notes_assistant,
    run_ticket_to_test_chain,
)


class Module4WorkflowRAGTest(unittest.TestCase):
    def test_w01_chain_fail_fast_escalate_and_dlq(self):
        dlq = DeadLetterQueue()
        ok = run_ticket_to_test_chain(
            {"id": "REQ-003", "title": "Auth payment", "type": "feature", "acceptance_criteria": ["A1 check", "A2 check"]},
            dlq=dlq,
        )
        self.assertEqual(ok["status"], "completed")
        self.assertEqual(ok["stages"][-1]["output"]["next_action"], "await_human_spec_gate")

        esc = run_ticket_to_test_chain({"id": "REQ-002", "title": "Faster", "description": "Slow", "type": "feature"}, dlq=dlq)
        self.assertEqual(esc["status"], "escalated_low_confidence")

        bad_mid = run_ticket_to_test_chain(
            {"id": "REQ-003", "title": "Auth payment", "type": "feature"},
            test_plan_generator=lambda _t, _c: {"requires_human_gate": True, "test_cases": ["x"], "rollback_note": ""},
            dlq=dlq,
        )
        self.assertEqual(bad_mid["status"], "failed_intermediate_gate")
        self.assertEqual(bad_mid["stopped_at_stage"], "2_generate_tests")

        def _timeout(_t, _c):
            raise TimeoutError("transient")

        dl = run_ticket_to_test_chain({"id": "REQ-004", "title": "Bug crash", "type": "bug"}, test_plan_generator=_timeout, max_transient_retries=2, dlq=dlq)
        self.assertEqual(dl["status"], "dead_lettered")
        self.assertEqual(len(dl["delays"]), 2)
        self.assertGreaterEqual(len(dlq.items), 2)

    def test_w02_parallel_reconcile_voting_and_branch_timeout(self):
        conflict = run_parallel_review_workflow(
            [
                {"name": "test_review", "fn": lambda: {"verdict": "approve", "tokens_used": 100}},
                {"name": "security_review", "fn": lambda: {"verdict": "block", "tokens_used": 120}},
            ],
            voting_samples=["approve", "approve", "block"],
        )
        self.assertTrue(conflict["conflict_detected"])
        self.assertEqual(conflict["reconciled_verdict"], "hold_for_human_review")
        self.assertEqual(conflict["voting_check"]["majority_winner"], "approve")

        tout = run_parallel_review_workflow(
            [
                {"name": "slow", "timeout_s": 0.05, "fn": lambda: (time.sleep(0.2), {"verdict": "approve", "tokens_used": 50})[1]},
                {"name": "security_review", "timeout_s": 1.0, "fn": lambda: {"verdict": "approve", "tokens_used": 80}},
            ]
        )
        self.assertEqual(tout["timed_out_branches"], ["slow"])
        self.assertFalse(tout["passed_rubric"])

    def test_w03_w04_kill_switch_tracing_and_secret_scrubbing(self):
        with tempfile.TemporaryDirectory() as td:
            tr = Path(td) / "ops.jsonl"
            fb = Path(td) / "fb.jsonl"
            cards = [{"id": "REQ-001", "title": "Filter", "station": "build"}]
            res = run_release_notes_assistant(cards, config=ReleaseNotesSolutionConfig(), trace_path=tr, feedback_path=fb, secret_env_sample="gho_FAKE_SECRET_123456")
            self.assertEqual(res["status"], "ok")
            self.assertIn("REQ-001", res["notes_markdown"])
            self.assertNotIn("gho_FAKE_SECRET_123456", tr.read_text(encoding="utf-8"))

            halted = run_release_notes_assistant(cards, config=ReleaseNotesSolutionConfig(kill_switch_enabled=True), trace_path=tr)
            self.assertEqual(halted["status"], "halted_by_kill_switch")

    def test_h01_h02_permissions_ag18_and_3level_skill_trace(self):
        probes = run_h01_permission_probe()
        self.assertEqual(probes["read_probe"]["decision"], "allow")
        self.assertEqual(probes["write_probe_in_plan_mode"]["decision"], "deny")
        self.assertEqual(probes["delete_probe"]["decision"], "deny")
        self.assertEqual(probes["shell_rm_rf_probe"]["decision"], "deny")
        self.assertEqual(len(AG18_FRAMEWORK_COMPARISON), 3)

        harness = SkillHarness(REPO_ROOT / "skills", HookEngine(role="reader", mode="plan"))
        l1 = harness.level1_discover()
        self.assertTrue(any(s["name"] == "request-triage" for s in l1))
        hit = harness.select_and_load("Chấm điểm rủi ro yêu cầu", requested_resource="references/scoring-rules.md")
        self.assertTrue(hit["found"] and hit["selected"] and hit["level2_loaded"] and hit["level3_loaded"])
        miss = harness.select_and_load("Viết thơ mùa xuân")
        self.assertTrue(miss["found"] and not miss["selected"] and not miss["level2_loaded"])
        # Traversal blocked at Level 3
        esc = harness.select_and_load("Chấm điểm rủi ro", requested_resource="../../README.md")
        self.assertTrue(esc["level2_loaded"] and not esc["level3_loaded"])

    def test_r01_r02_pe15_recency_abstention_and_ag17_stop_rule(self):
        chunks = build_corpus()
        retriever = HybridRetriever(chunks)
        self.assertGreaterEqual(len(chunks), 10)

        # PE 15: chunks must live in USER turn, never system
        pkg = build_pe15_rag_prompt("GATE-01?", retriever.search("GATE-01", top_k=2))
        self.assertEqual(pkg["chunks_placed_in"], "user_turn")
        self.assertIn("<documents>", pkg["user"])
        self.assertNotIn("<chunk", pkg["system"])

        # Recency conflict resolution between ADR-001 (2026-10) and ADR-002 (2026-12)
        conflict = answer_with_citations("Chính sách release ADR-001 ADR-002 kill switch rollback", retriever, top_k=4, min_score=0.10, min_coverage=0.15)
        self.assertFalse(conflict["abstained"])
        self.assertTrue(conflict["conflict_resolved_by_recency"])
        self.assertTrue(conflict["citations"][0].startswith("ADR-002"))

        # Exact abstention wording on unanswerable question
        abs_res = answer_with_citations("Giá vé máy bay đi Paris là bao nhiêu?", retriever, top_k=3)
        self.assertTrue(abs_res["abstained"])
        self.assertEqual(abs_res["answer"], EXACT_NOT_FOUND)

        # AG 17 stop rule
        ag = run_agentic_rag(["GATE-01 rollback", "ADR-002 kill switch"], retriever, search_budget=2, min_sources_per_q=2)
        self.assertLessEqual(ag["searches_used"], 2)

        # Chunk provenance check
        std_chunks = chunk_markdown_document(REPO_ROOT / "data" / "seed" / "standards.md", doc_id="STD-01", title="Standards", source="data/seed/standards.md")
        self.assertTrue(all(c.chunk_id.startswith("STD-01#c") and c.source == "data/seed/standards.md" for c in std_chunks))

        # R02 suite metrics sanity check
        res = evaluate_rag_suite(
            [
                {"id": "T1", "question": "GATE-01 xác thực thanh toán phân quyền", "expected_docs": ["STD-01"]},
                {"id": "T2", "question": "Giá cổ phiếu hôm nay bao nhiêu?", "expected_docs": []},
            ],
            retriever,
            top_k=3,
        )
        self.assertEqual(res["retrieval"]["recall_at_k"], 1.0)
        self.assertEqual(res["generation"]["abstention_rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
