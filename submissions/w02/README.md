# W02 — Parallel & evaluator workflows

Triển khai workflow song song (`sectioning` + đối chiếu `voting`) có timeout riêng cho từng nhánh và bước gộp đối chiếu xung đột chấm theo [`rubric.json`](./rubric.json) tại [`workflow_rag/workflows.py`](../../workflow_rag/workflows.py).

- **Bước gộp có đối chiếu (không chỉ nối):** phát hiện xung đột (`test_review: approve` vs `security_review: block`) → giữ an toàn `hold_for_human_review`.
- **Timeout riêng từng nhánh:** nhánh `test_review` vượt `0.05s` bị cô lập trong `timed_out_branches`, không chặn các nhánh khác và đánh `passed_rubric: false`.
- Theo dõi `total_tokens`, `estimated_cost_usd` và `elapsed_ms`.
- Bằng chứng thật: [`evidence/parallel-eval-result.json`](./evidence/parallel-eval-result.json).
