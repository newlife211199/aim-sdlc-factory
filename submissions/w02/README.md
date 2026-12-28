# W02 — Parallel & evaluator workflows

Triển khai workflow song song (`sectioning` + đối chiếu `voting`) có timeout riêng cho từng nhánh và bước gộp đối chiếu xung đột chấm theo [`rubric.json`](./rubric.json) tại [`workflow_rag/workflows.py`](../../workflow_rag/workflows.py).

- **Bước gộp có đối chiếu (không chỉ nối):** phát hiện xung đột (`test_review: approve` vs `security_review: block`) → giữ an toàn `hold_for_human_review`.
- **Timeout riêng từng nhánh & cô lập lỗi:** dùng `FIRST_COMPLETED` theo deadline từng nhánh, bắt exception riêng từng nhánh, nhánh `test_review` vượt `0.05s` bị cô lập và đánh `passed_rubric: false` (`0.675`, xung đột `0.605` — không tự cộng điểm ảo).
- **Thực thi voting thật:** chạy các `voting_callables`, cộng token/cost và **giữ `hold_for_human_review` khi hòa phiếu** (không fail-open).
- Bảng đối chiếu chất lượng vs chi phí (`single_pass_measured` chạy thật vs `parallel_sectioning_3_branches` vs `sectioning_plus_3x_voting`) trong [`evidence/parallel-eval-result.json`](./evidence/parallel-eval-result.json).
