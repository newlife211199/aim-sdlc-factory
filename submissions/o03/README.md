# O03 — Evaluator & aggregation

- [`agent/orchestrator.py`](../../agent/orchestrator.py): `evaluate_synthesis()` chấm độc lập tách rời generator theo rubric có trọng số (`groundedness: 0.45`, `completeness: 0.30`, `failed_subtask_disclosure: 0.25`), khử trùng lặp `draft_claims` (`REV-014` đã vá) và kiểm groundedness chặt (mọi ý phải có mặt trong output worker).
- `run_evaluator_optimizer()` chạy tối đa **`max_rounds = 3`**, dừng sớm khi không cải thiện, và **trả bản tốt nhất (`best_so_far`)** thay vì bản cuối.
- Bằng chứng trước/sau tại [`evidence/eval-optimizer-trace.json`](./evidence/eval-optimizer-trace.json): round 1 loại ý bịa (`Invented unverified SLA`), round 2 đạt `1.0` (ghi đủ `REQ-003`, `GATE-01`, và nêu `metrics-worker` lỗi), round 3 cố ý kém hơn vẫn ship bản round 2 (`best_score: 1.0`).
- Pipeline hiệu chuẩn rubric 30 mẫu (`AG 12`, `threshold: 0.9` đồng bộ `run_evaluator_optimizer`) tại [`evidence/calibration-30.json`](./evidence/calibration-30.json) — *ghi rõ đây là fixture ngoại tuyến 30 mẫu sẵn sàng để thay bằng điểm chấm thật của mentor trước khi lên production*.
