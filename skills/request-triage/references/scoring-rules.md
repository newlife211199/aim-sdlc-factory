# Deterministic Scoring Rules (`scripts/triage.py`)

This reference documents the exact scoring and routing logic implemented in
`skills/request-triage/scripts/triage.py`. Do **not** recalculate scores by hand
when executing the skill; always invoke the script and report its output verbatim.

## 1. Input Contract

| Field | Required | Type | Validation / Notes |
|---|---|---|---|
| `id` | Yes | non-empty `string` | e.g. `REQ-001`. Raises `TriageError` if missing/blank. |
| `title` | Yes | non-empty `string` | Short request summary. Raises `TriageError` if missing/blank. |
| `type` | Yes | `string` (case-insensitive) | Must be one of `feature`, `bug`, `chore`. Raises `TriageError` otherwise. |
| `description` | No | `string` | Defaults to `""`. Treated as missing if length < 40 chars after strip. |
| `user_value` | No | `string` | Defaults to `""`. Treated as missing if empty after strip. |
| `acceptance_criteria` | No | `list[str]` | Defaults to `[]`. Blank strings stripped. Needs ≥ 2 items. |
| `constraints` | No | `list[str]` | Defaults to `[]`. Blank strings stripped. Needs ≥ 1 item. |
| `affected_areas` | No | `list[str]` | Defaults to `[]`. Blank strings stripped. Needs ≥ 1 item. |

## 2. Completeness Score

Starts at **100**, floor **0**. Deductions:

| Condition | Deduction | Exact `missing_information` entry |
|---|---:|---|
| `len(description) < 40` | `-30` | `Mô tả đủ rõ (tối thiểu khoảng 40 ký tự)` |
| `not user_value` | `-20` | `Giá trị cho người dùng / lý do làm` |
| `len(acceptance_criteria) < 2` | `-30` | `Ít nhất 2 tiêu chí nghiệm thu kiểm chứng được` |
| `not constraints` | `-10` | `Ràng buộc (phạm vi, tương thích, deadline, điều cấm)` |
| `not affected_areas` | `-10` | `Khu vực code/hệ thống bị ảnh hưởng` |

## 3. Risk Score

Starts from base score by `type`, capped at **100**:

| `type` | Base risk |
|---|---:|
| `feature` | `20` |
| `bug` | `30` |
| `chore` | `10` |

Additional risk factors:

- **Multiple affected areas:** if `len(affected_areas) > 1`, add `min(20, (len(affected_areas) - 1) * 10)`.
- **Missing acceptance criteria:** if `len(acceptance_criteria) < 2`, add `+15`.
- **High-risk keyword match:** lowercase text across `[title, description, user_value, *acceptance_criteria, *constraints, *affected_areas]` matched with non-alphanumeric ASCII boundaries (`(?<![a-z0-9])<keyword>(?![a-z0-9])`) so snake_case identifiers like `auth_service` and `delete_user` are caught while non-risk words like `author` do not false-positive:

| Keyword | Points |
|---|---:|
| `auth` | `+25` |
| `authentication` | `+25` |
| `payment` | `+25` |
| `billing` | `+20` |
| `migration` | `+20` |
| `delete` | `+15` |
| `security` | `+25` |
| `permission` | `+20` |
| `production` | `+15` |
| `password` | `+25` |

Each keyword is added at most once if present anywhere in the searchable text.

## 4. Estimate Points

```text
estimate_points = 1 + len(affected_areas) + max(0, len(acceptance_criteria) - 2)
if risk_score >= 70:
    estimate_points += 3
elif risk_score >= 45:
    estimate_points += 1
```

## 5. Decision & Gate Thresholds

Evaluated in strict top-down order:

| Priority | Condition | `decision` | `next_station` | `gate` | Rationale |
|---:|---|---|---|---|---|
| 1 | `completeness_score < 60` | `needs-info` | `intake` | `human` | Insufficient information to write a reliable spec. |
| 2 | `risk_score >= 70` | `spec-review` | `spec` | `human` | Complete enough, but high risk requires human spec approval before build. |
| 3 | Otherwise | `ready-for-spec` | `spec` | `auto` | Complete enough and risk within threshold; proceed to spec. |

## 6. Alignment with Board Standards

Origin: AIM SDLC Factory board standards (`data/seed/standards.md` in the source repo).

- **`SPEC-01`**: Requests must state problem, user value, ≥ 2 verifiable acceptance criteria, scope constraints, and affected areas — missing items send the card back to `intake`.
- **`GATE-01`**: Changes touching authentication, payment, permission, migration, data deletion, or production require human approval before build and release; the model must never skip this gate.

## 7. Input Safety Guards (CLI & JSON)

- Rejects duplicate JSON keys via `object_pairs_hook` (prevents last-key-wins keyword hiding).
- Rejects non-string `description`/`user_value` types (no silent `str()` coercion).
- Caps file and `stdin` inputs at `1,048,576` bytes (`MAX_INPUT_BYTES`), checks `stat.S_ISREG` for files (rejects directories/FIFOs/devices), and handles `UnicodeDecodeError` with exit code `2`.
