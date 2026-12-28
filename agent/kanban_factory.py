"""Lõi bảng Kanban SDLC thật của AIM SDLC Factory.

Mọi quyết định cổng do code xác định xử lý: triage chấm điểm bằng Skill
Module 1, chuyển cột phải qua kiểm tra điều kiện, build/kiểm thử/review
chỉ ghi kết quả thật do người nhập — hệ thống không tự sinh kết quả.
Trạng thái lưu trong SQLite, chạy ngoại tuyến, chỉ thư viện chuẩn.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "request-triage" / "scripts"))

from triage import TriageError, triage_request  # noqa: E402

STATIONS = [
    "intake",
    "spec",
    "spec_gate",
    "build",
    "test_gate",
    "review",
    "release_gate",
    "released",
]

STATION_LABELS = {
    "intake": "Mới / Thiếu thông tin",
    "spec": "Viết spec",
    "spec_gate": "Chờ duyệt spec",
    "build": "Đang làm",
    "test_gate": "Kiểm thử",
    "review": "Review",
    "release_gate": "Chờ release",
    "released": "Đã release",
}

PRIORITIES = ("low", "normal", "high", "urgent")
PRIORITY_LABELS = {
    "low": "Thấp",
    "normal": "Thường",
    "high": "Cao",
    "urgent": "Khẩn",
}

# Cột đặt sẵn cho dữ liệu mẫu để mở bảng lên là thấy đủ các cột.
SEED_PROGRESS = {
    "REQ-001": "build",
    "REQ-002": "intake",
    "REQ-003": "spec",
    "REQ-004": "test_gate",
    "REQ-005": "review",
    "REQ-006": "spec",
}

SCHEMA_VERSION = 2


class FactoryError(ValueError):
    """Lỗi nghiệp vụ; `errors` giữ danh sách lỗi chi tiết khi có nhiều mục."""

    def __init__(self, message: str, errors: list[str] | None = None):
        super().__init__(message)
        self.errors = errors or [message]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_str(value: Any) -> str:
    return str(value or "").strip()


def _clean_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _validate_priority(value: Any) -> str:
    priority = _clean_str(value).lower() or "normal"
    if priority not in PRIORITIES:
        raise FactoryError(
            "Ưu tiên phải là một trong: " + ", ".join(PRIORITIES) + "."
        )
    return priority


def _validate_due_date(value: Any) -> str:
    due = _clean_str(value)
    if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
        raise FactoryError("Hạn chót phải theo định dạng YYYY-MM-DD.")
    if due:
        try:
            datetime.strptime(due, "%Y-%m-%d")
        except ValueError as exc:
            raise FactoryError("Hạn chót không phải ngày hợp lệ.") from exc
    return due


def card_text(req: dict[str, Any]) -> str:
    """Văn bản dữ liệu thẻ đưa vào prompt P01 và làm nguồn đối chiếu trích dẫn."""
    lines = [
        f"Mã yêu cầu: {req['id']}",
        f"Tiêu đề: {req['title']}",
        f"Mô tả: {req['description']}",
    ]
    if req.get("user_value"):
        lines.append(f"Giá trị người dùng: {req['user_value']}")
    if req.get("constraints"):
        lines.append("Ràng buộc: " + "; ".join(req["constraints"]) + ".")
    if req.get("affected_areas"):
        lines.append("Khu vực ảnh hưởng: " + ", ".join(req["affected_areas"]) + ".")
    if req.get("acceptance_criteria"):
        lines.append(
            "Điều kiện nghiệm thu nêu trong yêu cầu: "
            + "; ".join(req["acceptance_criteria"])
            + "."
        )
    return "\n".join(lines)


def spec_draft(req: dict[str, Any], triage: dict[str, Any]) -> str:
    """Bản nháp spec ghép xác định từ dữ liệu thẻ, không thêm nội dung ngoài thẻ."""
    acceptance = "\n".join(f"- [ ] {item}" for item in req["acceptance_criteria"])
    if not acceptance:
        acceptance = "- (Chưa có tiêu chí nghiệm thu — bổ sung trước khi duyệt.)"
    constraints = "\n".join(f"- {item}" for item in req["constraints"]) or "- Không có"
    areas = ", ".join(req["affected_areas"]) or "chưa xác định"
    return (
        f"# Spec {req['id']} — {req['title']}\n\n"
        "> Bản nháp tạo từ dữ liệu thẻ — người phụ trách sửa và chịu trách "
        "nhiệm nội dung trước khi đưa qua cổng duyệt.\n\n"
        f"## Vấn đề\n{req['description'] or '(chưa nêu)'}\n\n"
        f"## Giá trị\n{req['user_value'] or '(chưa nêu)'}\n\n"
        f"## Phạm vi\nKhu vực ảnh hưởng: {areas}. "
        f"Ước lượng {triage['estimate_points']} điểm, rủi ro {triage['risk_score']}/100.\n\n"
        f"## Tiêu chí nghiệm thu\n{acceptance}\n\n"
        f"## Ràng buộc\n{constraints}\n"
    )


def validate_ac_payload(req: dict[str, Any], payload: Any) -> list[str]:
    """Validate JSON output theo schema P01; trả danh sách lỗi, rỗng là đạt."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["Output phải là một JSON object duy nhất."]
    expected_top = {"request_id", "acceptance_criteria", "missing_information"}
    if set(payload) != expected_top:
        errors.append(
            "Trường cấp trên phải đúng gồm request_id, acceptance_criteria, "
            f"missing_information; nhận được: {sorted(payload)}."
        )
    if payload.get("request_id") != req["id"]:
        errors.append(
            f"request_id phải là {req['id']}, nhận được {payload.get('request_id')!r}."
        )
    criteria = payload.get("acceptance_criteria")
    if not isinstance(criteria, list):
        errors.append("acceptance_criteria phải là một mảng.")
        criteria = []
    missing = payload.get("missing_information")
    if not isinstance(missing, list) or not all(
        isinstance(item, str) and item.strip() for item in missing or []
    ):
        errors.append("missing_information phải là mảng các chuỗi không rỗng.")
    source = re.sub(r"\s+", " ", card_text(req).strip())
    expected_item = {"id", "criterion", "verification", "source_quote"}
    seen_criteria: set[str] = set()
    for index, item in enumerate(criteria, start=1):
        label = f"Tiêu chí thứ {index}"
        if not isinstance(item, dict):
            errors.append(f"{label}: phải là một object.")
            continue
        if set(item) != expected_item:
            errors.append(
                f"{label}: trường phải đúng gồm id, criterion, verification, "
                f"source_quote; nhận được: {sorted(item)}."
            )
        if item.get("id") != f"AC-{index}":
            errors.append(f"{label}: id phải là AC-{index}, nhận được {item.get('id')!r}.")
        for field in ("criterion", "verification", "source_quote"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                errors.append(f"{label}: {field} phải là chuỗi không rỗng.")
        crit = item.get("criterion")
        if isinstance(crit, str) and crit.strip():
            crit_norm = re.sub(r"\s+", " ", crit.strip()).lower()
            if crit_norm in seen_criteria:
                errors.append(f"{label}: nội dung criterion bị trùng.")
            seen_criteria.add(crit_norm)
        quote = item.get("source_quote")
        if isinstance(quote, str) and quote.strip():
            quote_norm = re.sub(r"\s+", " ", quote.strip())
            if quote_norm not in source:
                errors.append(
                    f"{label}: source_quote không có nguyên văn trong dữ liệu thẻ "
                    "(nghi trích dẫn bịa)."
                )
    if not criteria and isinstance(missing, list) and not missing:
        errors.append(
            "Không có tiêu chí nào thì missing_information phải liệt kê "
            "thông tin còn thiếu."
        )
    return errors


class Factory:
    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()
        if not self._seeded():
            self._load_sample_data()
            self._set_seeded()

    # -- schema / migration -------------------------------------------------
    def _init_schema(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                type TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                user_value TEXT NOT NULL DEFAULT '',
                acceptance_json TEXT NOT NULL DEFAULT '[]',
                constraints_json TEXT NOT NULL DEFAULT '[]',
                areas_json TEXT NOT NULL DEFAULT '[]',
                station TEXT NOT NULL,
                spec TEXT NOT NULL DEFAULT '',
                artifacts_json TEXT NOT NULL DEFAULT '{}',
                history_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        columns = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(requests)").fetchall()
        }
        additions = {
            "assignee": "TEXT NOT NULL DEFAULT ''",
            "priority": "TEXT NOT NULL DEFAULT 'normal'",
            "due_date": "TEXT NOT NULL DEFAULT ''",
            "is_sample": "INTEGER NOT NULL DEFAULT 0",
            "ac_json": "TEXT NOT NULL DEFAULT '[]'",
        }
        for name, definition in additions.items():
            if name not in columns:
                self.conn.execute(
                    f"ALTER TABLE requests ADD COLUMN {name} {definition}"
                )
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version < SCHEMA_VERSION:
            # DB bản cũ chỉ chứa kết quả build/kiểm thử/review tự sinh;
            # gỡ chúng để bảng chỉ còn ghi kết quả thật do người nhập.
            rows = self.conn.execute(
                "SELECT id, artifacts_json, history_json FROM requests"
            ).fetchall()
            for row in rows:
                artifacts = json.loads(row["artifacts_json"] or "{}")
                if artifacts:
                    history = json.loads(row["history_json"] or "[]")
                    history.append(
                        {
                            "at": _now(),
                            "event": "Nâng cấp bảng thật: đã gỡ kết quả "
                            "build/kiểm thử/review tự sinh của bản cũ; "
                            "ghi lại kết quả thật khi có.",
                        }
                    )
                    self.conn.execute(
                        "UPDATE requests SET artifacts_json = '{}', "
                        "history_json = ? WHERE id = ?",
                        (json.dumps(history, ensure_ascii=False), row["id"]),
                    )
            if rows:
                self._set_seeded()
            self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self.conn.commit()

    def _seeded(self) -> bool:
        row = self.conn.execute(
            "SELECT value FROM meta WHERE key = 'seeded'"
        ).fetchone()
        return bool(row and row["value"] == "1")

    def _set_seeded(self) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES ('seeded', '1') "
            "ON CONFLICT(key) DO UPDATE SET value = '1'"
        )
        self.conn.commit()

    # -- serialization -----------------------------------------------------
    def _row_to_request(self, row: sqlite3.Row) -> dict[str, Any]:
        req = {
            "id": row["id"],
            "title": row["title"],
            "type": row["type"],
            "description": row["description"],
            "user_value": row["user_value"],
            "acceptance_criteria": json.loads(row["acceptance_json"]),
            "ac_details": json.loads(row["ac_json"] or "[]"),
            "constraints": json.loads(row["constraints_json"]),
            "affected_areas": json.loads(row["areas_json"]),
            "station": row["station"],
            "station_label": STATION_LABELS[row["station"]],
            "assignee": row["assignee"],
            "priority": row["priority"],
            "priority_label": PRIORITY_LABELS.get(row["priority"], row["priority"]),
            "due_date": row["due_date"],
            "is_sample": bool(row["is_sample"]),
            "spec": row["spec"],
            "artifacts": json.loads(row["artifacts_json"]),
            "history": json.loads(row["history_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        req["triage"] = triage_request(req)
        req["gates"] = self._gate_status(req)
        return req

    def _gate_status(self, req: dict[str, Any]) -> dict[str, Any]:
        artifacts = req.get("artifacts", {})
        high_risk = req["triage"]["gate"] == "human"
        return {
            "high_risk": high_risk,
            "spec_approved": bool(artifacts.get("spec_approval")),
            "build_recorded": bool(artifacts.get("build")),
            "tests_passed": bool((artifacts.get("tests") or {}).get("passed")),
            "review_approved": (artifacts.get("review") or {}).get("decision")
            == "approve",
        }

    def _save(self, req: dict[str, Any]) -> None:
        self.conn.execute(
            """
            INSERT INTO requests (id, title, type, description, user_value,
                acceptance_json, ac_json, constraints_json, areas_json, station,
                assignee, priority, due_date, is_sample, spec,
                artifacts_json, history_json, created_at, updated_at)
            VALUES (:id, :title, :type, :description, :user_value,
                :acceptance_json, :ac_json, :constraints_json, :areas_json,
                :station, :assignee, :priority, :due_date, :is_sample, :spec,
                :artifacts_json, :history_json, :created_at, :updated_at)
            ON CONFLICT(id) DO UPDATE SET
                title=excluded.title, type=excluded.type,
                description=excluded.description, user_value=excluded.user_value,
                acceptance_json=excluded.acceptance_json, ac_json=excluded.ac_json,
                constraints_json=excluded.constraints_json,
                areas_json=excluded.areas_json, station=excluded.station,
                assignee=excluded.assignee, priority=excluded.priority,
                due_date=excluded.due_date, is_sample=excluded.is_sample,
                spec=excluded.spec, artifacts_json=excluded.artifacts_json,
                history_json=excluded.history_json, updated_at=excluded.updated_at
            """,
            {
                "id": req["id"],
                "title": req["title"],
                "type": req["type"],
                "description": req["description"],
                "user_value": req["user_value"],
                "acceptance_json": json.dumps(
                    req["acceptance_criteria"], ensure_ascii=False
                ),
                "ac_json": json.dumps(req.get("ac_details", []), ensure_ascii=False),
                "constraints_json": json.dumps(req["constraints"], ensure_ascii=False),
                "areas_json": json.dumps(req["affected_areas"], ensure_ascii=False),
                "station": req["station"],
                "assignee": req.get("assignee", ""),
                "priority": req.get("priority", "normal"),
                "due_date": req.get("due_date", ""),
                "is_sample": 1 if req.get("is_sample") else 0,
                "spec": req.get("spec", ""),
                "artifacts_json": json.dumps(req.get("artifacts", {}), ensure_ascii=False),
                "history_json": json.dumps(req.get("history", []), ensure_ascii=False),
                "created_at": req["created_at"],
                "updated_at": _now(),
            },
        )
        self.conn.commit()

    def _log(self, req: dict[str, Any], event: str) -> None:
        req.setdefault("history", []).append({"at": _now(), "event": event})

    # -- queries -----------------------------------------------------------
    def list_requests(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM requests ORDER BY id").fetchall()
        return [self._row_to_request(row) for row in rows]

    def get(self, request_id: str) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT * FROM requests WHERE id = ?", (request_id,)
        ).fetchone()
        if row is None:
            raise FactoryError(f"Không tìm thấy yêu cầu {request_id}.")
        return self._row_to_request(row)

    def state(self) -> dict[str, Any]:
        requests = self.list_requests()
        stats = {
            "total": len(requests),
            "sample": sum(1 for r in requests if r["is_sample"]),
            "waiting_gate": sum(
                1 for r in requests if r["station"] in ("spec_gate", "release_gate")
            ),
            "needs_info": sum(1 for r in requests if r["station"] == "intake"),
            "released": sum(1 for r in requests if r["station"] == "released"),
            "avg_risk": round(
                sum(r["triage"]["risk_score"] for r in requests) / len(requests)
            )
            if requests
            else 0,
        }
        return {
            "stations": [
                {"id": s, "label": STATION_LABELS[s]} for s in STATIONS
            ],
            "priorities": [
                {"id": p, "label": PRIORITY_LABELS[p]} for p in PRIORITIES
            ],
            "requests": requests,
            "stats": stats,
        }

    # -- dữ liệu mẫu ---------------------------------------------------------
    def _load_sample_data(self) -> None:
        seed = json.loads(
            (ROOT / "data" / "seed" / "requests.json").read_text(encoding="utf-8")
        )
        for item in seed:
            if self.conn.execute(
                "SELECT 1 FROM requests WHERE id = ?", (item["id"],)
            ).fetchone():
                continue
            req = self._new_request(item, log_event="Nạp dữ liệu mẫu", is_sample=True)
            target = SEED_PROGRESS.get(req["id"], req["station"])
            if STATIONS.index(target) > STATIONS.index(req["station"]):
                req["station"] = target
                self._log(
                    req,
                    f"Dữ liệu mẫu: đặt sẵn ở cột {STATION_LABELS[target]} "
                    "để xem bảng; chưa có kết quả build/kiểm thử/review nào.",
                )
            self._save(req)

    def reset(self) -> dict[str, Any]:
        """Nạp lại dữ liệu mẫu, giữ nguyên các thẻ thật người dùng đã tạo."""
        self.conn.execute("DELETE FROM requests WHERE is_sample = 1")
        self.conn.commit()
        self._load_sample_data()
        self._set_seeded()
        return self.state()

    def delete_sample_data(self) -> dict[str, Any]:
        cursor = self.conn.execute("DELETE FROM requests WHERE is_sample = 1")
        self.conn.commit()
        self._set_seeded()
        return {"deleted_sample": cursor.rowcount, **{"state": self.state()}}

    # -- CRUD ----------------------------------------------------------------
    def _new_request(
        self, data: dict[str, Any], log_event: str, is_sample: bool = False
    ) -> dict[str, Any]:
        try:
            triage = triage_request(data)
        except TriageError as exc:
            raise FactoryError(str(exc)) from exc
        req = {
            "id": _clean_str(data["id"]),
            "title": _clean_str(data["title"]),
            "type": _clean_str(data["type"]).lower(),
            "description": _clean_str(data.get("description")),
            "user_value": _clean_str(data.get("user_value")),
            "acceptance_criteria": _clean_list(data.get("acceptance_criteria")),
            "ac_details": [],
            "constraints": _clean_list(data.get("constraints")),
            "affected_areas": _clean_list(data.get("affected_areas")),
            "station": "intake" if triage["decision"] == "needs-info" else "spec",
            "assignee": _clean_str(data.get("assignee")),
            "priority": _validate_priority(data.get("priority")),
            "due_date": _validate_due_date(data.get("due_date")),
            "is_sample": is_sample,
            "spec": "",
            "artifacts": {},
            "history": [],
            "created_at": _now(),
            "updated_at": _now(),
        }
        self._log(
            req,
            f"{log_event}. Triage: {triage['decision']} "
            f"(đầy đủ {triage['completeness_score']}, rủi ro {triage['risk_score']}).",
        )
        return req

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        if not _clean_str(data.get("id")):
            existing = {r["id"] for r in self.list_requests()}
            number = 1
            while f"REQ-{number:03d}" in existing:
                number += 1
            data = {**data, "id": f"REQ-{number:03d}"}
        if self.conn.execute(
            "SELECT 1 FROM requests WHERE id = ?", (_clean_str(data["id"]),)
        ).fetchone():
            raise FactoryError(f"Mã yêu cầu {data['id']} đã tồn tại.")
        req = self._new_request(data, log_event="Tạo yêu cầu mới")
        self._save(req)
        return self.get(req["id"])

    def update(self, request_id: str, data: dict[str, Any]) -> dict[str, Any]:
        current = self.get(request_id)
        req = {**current}
        # Trường quản lý sửa được ở mọi cột.
        if "assignee" in data:
            req["assignee"] = _clean_str(data.get("assignee"))
        if "priority" in data:
            req["priority"] = _validate_priority(data.get("priority"))
        if "due_date" in data:
            req["due_date"] = _validate_due_date(data.get("due_date"))
        if "spec" in data:
            req["spec"] = str(data.get("spec") or "")
        content_fields = (
            "title", "type", "description", "user_value",
            "acceptance_criteria", "constraints", "affected_areas",
        )
        content_changed = any(
            field in data
            and (
                _clean_list(data.get(field))
                if field in ("acceptance_criteria", "constraints", "affected_areas")
                else _clean_str(data.get(field)).lower()
                if field == "type"
                else _clean_str(data.get(field))
            )
            != current[field]
            for field in content_fields
        )
        if content_changed:
            if current["station"] not in ("intake", "spec"):
                raise FactoryError(
                    "Nội dung yêu cầu chỉ sửa được khi thẻ ở cột "
                    "Mới / Thiếu thông tin hoặc Viết spec; các cột sau chỉ "
                    "sửa người phụ trách, ưu tiên, hạn chót và spec."
                )
            for field in content_fields:
                if field in data:
                    req[field] = (
                        _clean_list(data.get(field))
                        if field
                        in ("acceptance_criteria", "constraints", "affected_areas")
                        else _clean_str(data.get(field)).lower()
                        if field == "type"
                        else _clean_str(data.get(field))
                    )
            try:
                triage = triage_request(req)
            except TriageError as exc:
                raise FactoryError(str(exc)) from exc
            req["station"] = (
                "intake" if triage["decision"] == "needs-info" else "spec"
            )
            req["ac_details"] = []
            req["artifacts"].pop("spec_approval", None)
            self._log(req, f"Cập nhật nội dung. Triage lại: {triage['decision']}.")
        else:
            self._log(req, "Cập nhật thông tin thẻ.")
        self._save(req)
        return self.get(request_id)

    def delete(self, request_id: str) -> None:
        self.get(request_id)
        self.conn.execute("DELETE FROM requests WHERE id = ?", (request_id,))
        self.conn.commit()

    # -- spec & acceptance criteria -------------------------------------------
    def spec_draft(self, request_id: str) -> dict[str, Any]:
        req = self.get(request_id)
        return {"id": request_id, "draft": spec_draft(req, req["triage"])}

    def ac_prompt(self, request_id: str) -> dict[str, Any]:
        req = self.get(request_id)
        prompt_md = (ROOT / "submissions" / "p01" / "prompt.md").read_text(
            encoding="utf-8"
        )
        blocks = re.findall(r"```xml\n(.*?)```", prompt_md, re.DOTALL)
        template = "\n\n".join(block.strip() for block in blocks) if blocks else prompt_md
        safe_card_text = re.sub(
            r"<\s*/\s*request_data\s*>",
            "&lt;/request_data&gt;",
            card_text(req),
            flags=re.IGNORECASE,
        )
        return {
            "id": request_id,
            "prompt": template.replace("{{REQUEST_TEXT}}", safe_card_text),
        }

    def save_ac_json(self, request_id: str, data: dict[str, Any]) -> dict[str, Any]:
        req = self.get(request_id)
        payload = data.get("payload")
        if payload is None:
            raw = str(data.get("json_text") or "").strip()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise FactoryError(
                    "JSON không parse được.",
                    [f"JSON không parse được: {exc.msg} (dòng {exc.lineno})."],
                ) from exc
        errors = validate_ac_payload(req, payload)
        if errors:
            raise FactoryError("JSON tiêu chí nghiệm thu chưa đạt schema P01.", errors)
        req["ac_details"] = payload["acceptance_criteria"]
        req["acceptance_criteria"] = [
            item["criterion"] for item in payload["acceptance_criteria"]
        ]
        self._log(
            req,
            f"Lưu {len(req['acceptance_criteria'])} tiêu chí nghiệm thu từ "
            "JSON đã validate theo schema P01"
            + (
                f"; thông tin còn thiếu: {'; '.join(payload['missing_information'])}."
                if payload["missing_information"]
                else "."
            ),
        )
        # Tiêu chí mới có thể đổi kết quả triage khi thẻ còn ở đầu bảng.
        if req["station"] in ("intake", "spec"):
            triage = triage_request(req)
            req["station"] = (
                "intake" if triage["decision"] == "needs-info" else "spec"
            )
        self._save(req)
        return self.get(request_id)

    # -- chuyển cột & cổng ------------------------------------------------------
    def _move_blocker(self, req: dict[str, Any], target: str) -> str | None:
        """Lý do không chuyển được sang cột đích; None là chuyển được."""
        current = req["station"]
        triage = req["triage"]
        gates = req["gates"]
        cur, dst = STATIONS.index(current), STATIONS.index(target)
        if dst == cur:
            return "Thẻ đã ở cột này."
        if dst < cur:
            return None  # Kéo lùi luôn được; điều kiện cổng kiểm tra lại khi đi tiếp.
        # Rủi ro thấp đi thẳng Viết spec -> Đang làm, bỏ qua cột cổng duyệt.
        if dst > cur + 1 and not (current == "spec" and target == "build"):
            return (
                f"Không nhảy cóc từ {STATION_LABELS[current]} sang "
                f"{STATION_LABELS[target]}; đi từng cột qua các cổng."
            )
        if current == "intake":
            return "Yêu cầu còn thiếu thông tin: " + "; ".join(
                triage["missing_information"]
            )
        if current == "spec":
            if not req["spec"].strip():
                return "Chưa có spec: tạo bản nháp, sửa rồi lưu spec trước."
            if gates["high_risk"] and target == "build":
                return (
                    "Yêu cầu rủi ro cao bắt buộc qua cột Chờ duyệt spec "
                    "và được người duyệt trước khi Đang làm."
                )
            if not gates["high_risk"] and target == "spec_gate":
                return "Yêu cầu rủi ro thấp không cần cổng duyệt spec; chuyển thẳng sang Đang làm."
        if current == "spec_gate" and not gates["spec_approved"]:
            return "Chưa có quyết định duyệt spec của người duyệt."
        if current == "build" and not gates["build_recorded"]:
            return "Chưa ghi thông tin build thật (nhánh hoặc link PR)."
        if current == "test_gate" and not gates["tests_passed"]:
            return "Chưa ghi kết quả kiểm thử đạt."
        if current == "review" and not gates["review_approved"]:
            return "Chưa có quyết định review duyệt."
        if current == "release_gate":
            missing = []
            if not gates["tests_passed"]:
                missing.append("kiểm thử đạt")
            if not gates["review_approved"]:
                missing.append("review duyệt")
            if gates["high_risk"] and not gates["spec_approved"]:
                missing.append("duyệt spec cho yêu cầu rủi ro cao")
            if missing:
                return "Chưa đủ điều kiện release, còn thiếu: " + ", ".join(missing) + "."
            return "Release cần người duyệt bấm duyệt release kèm tên và ghi chú."
        return None

    def move(self, request_id: str, target: str) -> dict[str, Any]:
        if target not in STATIONS:
            raise FactoryError(f"Cột đích không hợp lệ: {target}.")
        req = self.get(request_id)
        blocker = self._move_blocker(req, target)
        if blocker:
            raise FactoryError(blocker)
        self._apply_move(req, target, f"Kéo thẻ sang cột {STATION_LABELS[target]}.")
        self._save(req)
        return self.get(request_id)

    def _apply_move(self, req: dict[str, Any], target: str, event: str) -> None:
        current = req["station"]
        req["station"] = target
        # Kéo lùi qua một cổng thì kết quả phía sau cổng đó không còn hiệu lực.
        if STATIONS.index(target) <= STATIONS.index("build") and STATIONS.index(
            current
        ) > STATIONS.index("build"):
            req["artifacts"].pop("tests", None)
            req["artifacts"].pop("review", None)
        if STATIONS.index(target) <= STATIONS.index("spec") and STATIONS.index(
            current
        ) > STATIONS.index("spec"):
            req["artifacts"].pop("spec_approval", None)
        self._log(req, event)

    def advance(self, request_id: str) -> dict[str, Any]:
        req = self.get(request_id)
        station = req["station"]
        if station == "released":
            raise FactoryError("Thẻ đã release, không còn cột tiếp theo.")
        if station == "spec" and req["gates"]["high_risk"]:
            target = "spec_gate"
        elif station == "spec":
            target = "build"
        else:
            target = STATIONS[STATIONS.index(station) + 1]
        return self.move(request_id, target)

    def approve(
        self, request_id: str, approver: str, note: str
    ) -> dict[str, Any]:
        req = self.get(request_id)
        approver, note = _clean_str(approver), _clean_str(note)
        if not approver or not note:
            raise FactoryError("Duyệt cổng cần tên người duyệt và ghi chú.")
        station = req["station"]
        if station == "spec_gate":
            if not req["spec"].strip():
                raise FactoryError("Chưa có spec để duyệt.")
            req["artifacts"]["spec_approval"] = {
                "approver": approver,
                "note": note,
                "at": _now(),
            }
            self._apply_move(
                req, "build", f"{approver} duyệt spec: {note}"
            )
        elif station == "release_gate":
            gates = req["gates"]
            missing = []
            if not gates["tests_passed"]:
                missing.append("kiểm thử đạt")
            if not gates["review_approved"]:
                missing.append("review duyệt")
            if gates["high_risk"] and not gates["spec_approved"]:
                missing.append("duyệt spec cho yêu cầu rủi ro cao")
            if missing:
                raise FactoryError(
                    "Chưa đủ điều kiện release, còn thiếu: "
                    + ", ".join(missing)
                    + "."
                )
            req["artifacts"]["release_approval"] = {
                "approver": approver,
                "note": note,
                "at": _now(),
            }
            self._apply_move(
                req, "released", f"{approver} duyệt release: {note}"
            )
        else:
            raise FactoryError(
                "Chỉ duyệt được khi thẻ ở cột Chờ duyệt spec hoặc Chờ release."
            )
        self._save(req)
        return self.get(request_id)

    def reject(
        self, request_id: str, approver: str = "", note: str = ""
    ) -> dict[str, Any]:
        req = self.get(request_id)
        approver, note = _clean_str(approver), _clean_str(note)
        if not approver or not note:
            raise FactoryError("Trả lại cổng cần tên người duyệt và ghi chú lý do.")
        back = {"spec_gate": "spec", "release_gate": "review"}
        if req["station"] not in back:
            raise FactoryError(
                "Chỉ trả lại được ở cột Chờ duyệt spec hoặc Chờ release."
            )
        target = back[req["station"]]
        self._apply_move(
            req,
            target,
            f"{approver} trả lại từ cổng duyệt: {note}",
        )
        self._save(req)
        return self.get(request_id)

    # -- ghi kết quả thật -------------------------------------------------------
    def record_build(self, request_id: str, data: dict[str, Any]) -> dict[str, Any]:
        req = self.get(request_id)
        if STATIONS.index(req["station"]) < STATIONS.index("build"):
            raise FactoryError("Thẻ chưa tới cột Đang làm, chưa ghi build được.")
        branch = _clean_str(data.get("branch"))
        pr_url = _clean_str(data.get("pr_url"))
        if not branch and not pr_url:
            raise FactoryError("Ghi build cần ít nhất tên nhánh hoặc link PR thật.")
        req["artifacts"]["build"] = {
            "branch": branch,
            "pr_url": pr_url,
            "note": _clean_str(data.get("note")),
            "recorded_by": _clean_str(data.get("recorded_by")),
            "at": _now(),
        }
        self._log(
            req,
            "Ghi build thật: "
            + (f"nhánh {branch}" if branch else "")
            + (f" PR {pr_url}" if pr_url else "")
            + ".",
        )
        self._save(req)
        return self.get(request_id)

    def record_test(self, request_id: str, data: dict[str, Any]) -> dict[str, Any]:
        req = self.get(request_id)
        if STATIONS.index(req["station"]) < STATIONS.index("test_gate"):
            raise FactoryError("Thẻ chưa tới cột Kiểm thử, chưa ghi kết quả được.")
        if "passed" not in data or not isinstance(data["passed"], bool):
            raise FactoryError("Kết quả kiểm thử phải ghi rõ đạt (true) hay không đạt (false).")
        passed = data["passed"]
        note = _clean_str(data.get("note"))
        if not passed and not note:
            raise FactoryError("Kiểm thử không đạt cần ghi chú lý do để người làm sửa.")
        req["artifacts"]["tests"] = {
            "passed": passed,
            "note": note,
            "evidence_url": _clean_str(data.get("evidence_url")),
            "recorded_by": _clean_str(data.get("recorded_by")),
            "at": _now(),
        }
        if passed:
            self._log(req, "Ghi kết quả kiểm thử: ĐẠT" + (f" — {note}" if note else "."))
        else:
            req["artifacts"].pop("review", None)
            self._apply_move(
                req, "build", f"Ghi kết quả kiểm thử: KHÔNG ĐẠT — {note} Thẻ quay về Đang làm."
            )
        self._save(req)
        return self.get(request_id)

    def record_review(self, request_id: str, data: dict[str, Any]) -> dict[str, Any]:
        req = self.get(request_id)
        if STATIONS.index(req["station"]) < STATIONS.index("review"):
            raise FactoryError("Thẻ chưa tới cột Review, chưa ghi review được.")
        decision = _clean_str(data.get("decision")).lower()
        reviewer = _clean_str(data.get("reviewer"))
        note = _clean_str(data.get("note"))
        if decision not in ("approve", "changes_requested"):
            raise FactoryError("Quyết định review phải là approve hoặc changes_requested.")
        if not reviewer:
            raise FactoryError("Ghi review cần tên người review.")
        if decision == "changes_requested" and not note:
            raise FactoryError("Review yêu cầu sửa cần ghi chú nội dung phải sửa.")
        req["artifacts"]["review"] = {
            "decision": decision,
            "reviewer": reviewer,
            "note": note,
            "at": _now(),
        }
        if decision == "approve":
            self._log(
                req, f"{reviewer} review: DUYỆT" + (f" — {note}" if note else ".")
            )
        else:
            self._apply_move(
                req,
                "build",
                f"{reviewer} review: YÊU CẦU SỬA — {note} Thẻ quay về Đang làm.",
            )
        self._save(req)
        return self.get(request_id)
