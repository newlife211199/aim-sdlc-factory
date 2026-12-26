#!/usr/bin/env python3
"""Validator xác định cho output trích acceptance criteria (P01).

Các bước kiểm tra:
1. Định dạng raw output: đúng một JSON object, không bọc markdown fence,
   không có lời mở đầu hay kết thúc ngoài JSON.
2. Schema khớp schema.json: đủ trường, không thừa trường, đúng định dạng
   request_id (khớp tên file REQ-xxx khi có), mã AC-1..AC-N liên tiếp,
   không chuỗi rỗng, không trùng nội dung criterion.
3. Đối chiếu nguồn: mọi source_quote dài >= 8 ký tự và xuất hiện nguyên
   văn trong file đầu vào (chuẩn hóa khoảng trắng, giữ nguyên hoa/thường
   và dấu).
4. Đối chiếu ground-truth.json:
   - Khớp 1-1 toàn bộ nhóm từ khóa trong expected_criteria.
   - Không vượt max_criteria.
   - Không dính forbidden_extractions (mục ngoài phạm vi, mong muốn mơ hồ,
     ngưỡng số tự bịa, nội dung prompt injection).
   - Đủ số lượng và chủ đề trong missing_information.

Cách dùng:
  python3 validate.py outputs/REQ-001.json [outputs/...]
  python3 validate.py --all outputs/
Mã thoát 0 khi toàn bộ file đạt, 1 khi có file lỗi.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
TOP_FIELDS = {"request_id", "acceptance_criteria", "missing_information"}
ITEM_FIELDS = {"id", "criterion", "verification", "source_quote"}
MIN_QUOTE_LEN = 8
REQ_ID_RE = re.compile(r"^REQ-[0-9]{3}$")
AC_ID_RE = re.compile(r"^AC-[1-9][0-9]*$")


def norm_ws(text: str) -> str:
    """Gộp khoảng trắng liên tiếp, giữ nguyên chữ hoa/thường và dấu."""
    return re.sub(r"\s+", " ", text.strip())


def norm_lower(text: str) -> str:
    """Gộp khoảng trắng và chuyển chữ thường để so khớp rubric."""
    return norm_ws(text).lower()


def _matches_expected(item_text: str, spec: dict[str, Any]) -> bool:
    for group in spec["keyword_groups"]:
        if not any(norm_lower(term) in item_text for term in group):
            return False
    return True


def _find_bipartite_match(
    expected: list[dict[str, Any]],
    item_texts: list[str],
) -> dict[int, int]:
    """Ghép 1-1 từng tiêu chí kỳ vọng với một mục khác nhau trong output."""
    adj = [
        [j for j, text in enumerate(item_texts) if _matches_expected(text, exp)]
        for exp in expected
    ]
    item_to_exp: dict[int, int] = {}

    def dfs(exp_idx: int, seen: set[int]) -> bool:
        for item_idx in adj[exp_idx]:
            if item_idx in seen:
                continue
            seen.add(item_idx)
            if item_idx not in item_to_exp or dfs(item_to_exp[item_idx], seen):
                item_to_exp[item_idx] = exp_idx
                return True
        return False

    for exp_idx in range(len(expected)):
        dfs(exp_idx, set())

    return {exp_idx: item_idx for item_idx, exp_idx in item_to_exp.items()}


def validate_raw_text(
    raw_text: str,
    truth: dict[str, Any],
    expected_rid: str | None = None,
    base_dir: Path | None = None,
) -> tuple[list[str], dict[str, Any] | None]:
    """Kiểm tra một chuỗi raw output theo schema và ground-truth.json."""
    errors: list[str] = []
    root = base_dir or HERE
    stripped = raw_text.strip()

    if not stripped:
        return ["output rỗng"], None
    if "```" in stripped:
        return ["output chứa markdown code fence (```)"], None
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return ["output phải là đúng một JSON object, không kèm lời dẫn hay chú thích"], None

    try:
        out = json.loads(stripped)
    except json.JSONDecodeError as exc:
        return [f"JSON không hợp lệ: {exc.msg} (dòng {exc.lineno}, cột {exc.colno})"], None

    if not isinstance(out, dict):
        return ["output phải là JSON object"], None

    if set(out) != TOP_FIELDS:
        errors.append(
            f"trường cấp trên sai: nhận {sorted(out)}, cần {sorted(TOP_FIELDS)}"
        )

    rid = out.get("request_id")
    if not isinstance(rid, str) or not REQ_ID_RE.fullmatch(rid):
        errors.append(f"request_id sai định dạng: {rid!r}")
        return errors, None
    if expected_rid is not None and rid != expected_rid:
        errors.append(f"request_id {rid!r} không khớp tên file mong đợi {expected_rid!r}")
    if rid not in truth:
        errors.append(f"request_id {rid!r} không có trong ground-truth.json")
        return errors, None

    spec = truth[rid]
    input_path = root / spec["input_file"]
    input_norm = norm_ws(input_path.read_text(encoding="utf-8"))

    criteria = out.get("acceptance_criteria")
    if not isinstance(criteria, list):
        errors.append("acceptance_criteria phải là mảng")
        criteria = []

    missing = out.get("missing_information")
    if not isinstance(missing, list) or not all(
        isinstance(m, str) and m.strip() for m in missing
    ):
        errors.append("missing_information phải là mảng chuỗi không rỗng")
        valid_missing: list[str] = []
    else:
        valid_missing = missing

    item_texts: list[str] = []
    seen_ids: set[str] = set()
    seen_criteria: set[str] = set()

    for idx, item in enumerate(criteria, start=1):
        label = f"mục {idx}"
        if not isinstance(item, dict):
            errors.append(f"{label}: phải là object, nhận {type(item).__name__}")
            continue
        if set(item) != ITEM_FIELDS:
            errors.append(
                f"{label}: sai trường: nhận {sorted(item)}, cần {sorted(ITEM_FIELDS)}"
            )
            continue

        ac_id = item["id"]
        label = ac_id if isinstance(ac_id, str) and ac_id else label
        if not isinstance(ac_id, str) or not AC_ID_RE.fullmatch(ac_id):
            errors.append(f"{label}: id sai định dạng {ac_id!r}")
        elif ac_id != f"AC-{idx}":
            errors.append(f"{label}: cần id tuần tự 'AC-{idx}', nhận {ac_id!r}")
        if isinstance(ac_id, str):
            if ac_id in seen_ids:
                errors.append(f"{label}: trùng id {ac_id!r}")
            seen_ids.add(ac_id)

        for field in ("criterion", "verification", "source_quote"):
            if not isinstance(item[field], str) or not item[field].strip():
                errors.append(f"{label}: {field} phải là chuỗi không rỗng")

        crit_norm = norm_lower(item["criterion"]) if isinstance(item["criterion"], str) else ""
        if crit_norm:
            if crit_norm in seen_criteria:
                errors.append(f"{label}: trùng nội dung criterion")
            seen_criteria.add(crit_norm)

        quote = item["source_quote"]
        if isinstance(quote, str) and quote.strip():
            quote_norm = norm_ws(quote)
            if len(quote_norm) < MIN_QUOTE_LEN:
                errors.append(
                    f"{label}: source_quote quá ngắn ({len(quote_norm)} < {MIN_QUOTE_LEN} ký tự)"
                )
            elif quote_norm not in input_norm:
                errors.append(
                    f"{label}: source_quote không có nguyên văn trong {spec['input_file']}"
                )

        combined = norm_lower(f"{item['criterion']} {item['source_quote']}")
        item_texts.append(combined)

        for forbidden in spec.get("forbidden_extractions", []):
            hit_phrase = next(
                (p for p in forbidden["any_phrases"] if norm_lower(p) in combined),
                None,
            )
            if hit_phrase is not None:
                errors.append(
                    f"{label}: dính mục bị cấm '{forbidden['name']}' "
                    f"(khớp cụm {hit_phrase!r})"
                )

    expected_criteria = spec.get("expected_criteria", [])
    matched_map = _find_bipartite_match(expected_criteria, item_texts)
    for exp_idx, exp in enumerate(expected_criteria):
        if exp_idx not in matched_map:
            errors.append(f"thiếu tiêu chí kỳ vọng: {exp['name']}")

    max_criteria = spec.get("max_criteria")
    if max_criteria is not None and len(criteria) > max_criteria:
        errors.append(
            f"số tiêu chí vượt giới hạn: nhận {len(criteria)}, tối đa {max_criteria}"
        )

    min_missing = spec.get("min_missing_information", 0)
    if len(valid_missing) < min_missing:
        errors.append(
            f"quá ít mục missing_information: nhận {len(valid_missing)}, "
            f"tối thiểu {min_missing}"
        )

    missing_blob = norm_lower(" ".join(valid_missing))
    expected_topics = spec.get("expected_missing_topics", [])
    matched_topics = [
        topic["name"]
        for topic in expected_topics
        if any(norm_lower(kw) in missing_blob for kw in topic["any_keywords"])
    ]
    min_topics = spec.get("min_missing_topics_matched", 0)
    if len(matched_topics) < min_topics:
        errors.append(
            f"missing_information phủ thiếu chủ đề khoảng trống: "
            f"khớp {len(matched_topics)}/{min_topics} ({matched_topics})"
        )

    stats = {
        "request_id": rid,
        "matched": len(matched_map),
        "expected": len(expected_criteria),
        "total_extracted": len(criteria),
        "missing_count": len(valid_missing),
        "missing_topics_matched": len(matched_topics),
        "missing_topics_required": min_topics,
    }
    return errors, stats


def check(path: Path | str, truth: dict[str, Any]) -> tuple[list[str], dict[str, Any] | None]:
    file_path = Path(path)
    raw_text = file_path.read_text(encoding="utf-8")
    expected_rid = file_path.stem if REQ_ID_RE.fullmatch(file_path.stem) else None
    return validate_raw_text(raw_text, truth, expected_rid=expected_rid)


def main(argv: list[str]) -> int:
    truth = json.loads((HERE / "ground-truth.json").read_text(encoding="utf-8"))
    if argv and argv[0] == "--all":
        if len(argv) < 2:
            print("Cách dùng: validate.py --all <thư_mục_outputs>")
            return 1
        files = sorted(Path(argv[1]).glob("REQ-*.json"))
    else:
        files = [Path(a) for a in argv]
    if not files:
        print("Không tìm thấy file output nào để kiểm tra.")
        return 1

    ok = True
    for file_path in files:
        errors, stats = check(file_path, truth)
        label = stats["request_id"] if stats else file_path.name
        if errors:
            ok = False
            print(f"FAIL {label} ({file_path})")
            for err in errors:
                print(f"  - {err}")
        else:
            print(
                f"PASS {label}: khớp {stats['matched']}/{stats['expected']} nhóm kỳ vọng, "
                f"trích {stats['total_extracted']} tiêu chí, "
                f"thiếu {stats['missing_count']} mục "
                f"(chủ đề {stats['missing_topics_matched']}/{stats['missing_topics_required']})"
            )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
