# EX · `x2` — Choosing the Right Pattern

Nguyên tắc từ `roadmap-overview`: **bắt đầu đơn giản nhất đủ giải quyết bài toán, chỉ nâng cấp độ phức tạp khi eval chứng minh được lợi ích vượt chi phí (token, latency, review, risk).**

## Cây quyết định áp dụng trong repo

```mermaid
flowchart TD
  Q1{"Bài toán có thứ tự bước cố định & kiểm định được bằng code?"}
  Q1 -- "Có" --> WF["Workflow xác định + Prompt có schema (W01/W02)"]
  Q1 -- "Không" --> Q2{"Cần tự lập kế hoạch & chọn tool động?"}
  Q2 -- "Không" --> P1["1 Prompt / Few-shot + Validator (P01–P03)"]
  Q2 -- "Có" --> Q3{"1 agent đủ ngữ cảnh & an toàn không?"}
  Q3 -- "Có" --> AG["Bounded Single Agent + Hooks (A01–A08)"]
  Q3 -- "Không" --> Q4{"Công việc tách độc lập được theo nhánh/chuyên môn?"}
  Q4 -- "Có" --> MA["Multi-agent song song cô lập / Orchestrator (M01–M03, O01–O03)"]
  Q4 -- "Không" --> AG
  RAG["RAG (R01–R02) = tool gắn vào BẤT KỲ pattern nào khi cần trích dẫn nguồn thật"]
```

## Bằng chứng lựa chọn pattern trong từng phần của repo

| Bài toán | Pattern đã chọn | Vì sao KHÔNG dùng pattern phức tạp hơn? | Bằng chứng đo thật |
|---|---|---|---|
| **Trích acceptance criteria từ REQ (`P01`)** | 1 prompt XML + `validate.py` | Đầu ra schema cố định, không cần vòng lặp agent | `submissions/p01/results.md`: 5/5 đúng schema, escape `</request_data>` chặn injection |
| **Phân loại mức độ nghiêm trọng bug (`P02`)** | Few-shot prompt (5 ví dụ) | Không cần tool ngoài hay RAG | `submissions/p02/results.md`: `severity` 70%→100%, exact match 7/10→9/10 |
| **Chấm điểm & định tuyến request (`S01–S07`)** | Agent Skill + script xác định (`triage.py`) | Logic điểm/rủi ro phải 100% deterministic | `submissions/s03/results.md`: hợp đồng chặt 12.5%→100%, F1 trigger 100% |
| **Video Factory Studio (`backend/`, `render/`)** | **Workflow xác định** (`script → draw → voice → render → music → qc → human`) | Mỗi video đều đi qua cùng 6 bước media có thể kiểm bằng `ffprobe`/`volumedetect`. Dùng Multi-agent tự do sẽ tăng latency, khó debug và rủi ro gọi TTS/publish sai | `render/voice.py` (retry có giới hạn), `backend/app.py` (`voice-rebuild` tái dùng cảnh tốt, `qc.json` kiểm thật) |
| **Tra cứu chuẩn kỹ thuật / ADR (`R01–R02`)** | Hybrid RAG (BM25 + TF-IDF) + abstain gate | Kho ADR có phiên bản thay thế (`ADR-002` supersedes `ADR-001`), cần trích dẫn nguyên văn và biết từ chối | `submissions/r02/evidence/rag-eval-results.json`: 18 câu, `recall@3=1.0`, `MRR=1.0`, `faithfulness=1.0`, `abstention=1.0` |
| **Điều phối SDLC nhiều bước (`A01–A08`)** | Bounded Agent (`plan`/`execute`) | Phải xử lý tool động + memory + checkpoint | `submissions/a03/evidence/eval-results.json`: `pass@3=1.0`, `pass^3=0.9`, 0 destructive ops |
| **Review song song test/docs/security (`M01–M03`)** | Multi-agent cô lập trên 3 worktree | 3 góc nhìn độc lập, 0 xung đột file | `submissions/m01/baseline-vs-multi.json` (`b524101`, `a5ec5e6`, `6a633be`) |
| **Định tuyến tác vụ dễ vs đa nhánh (`O01–O03`)** | `SimpleRouter` vs `OrchestratorWorkers` | Chỉ bật Orchestrator khi router đơn không đủ | `submissions/o01/evidence/router-vs-orchestrator.json` |
