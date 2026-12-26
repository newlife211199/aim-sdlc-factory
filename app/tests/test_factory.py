import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from factory import Factory, FactoryError  # noqa: E402

LOW_RISK = {
    "title": "Thêm nút xuất báo cáo",
    "type": "feature",
    "description": "Người dùng cần xuất báo cáo tháng ra tệp để gửi cho kế toán kiểm tra.",
    "user_value": "Tiết kiệm thời gian tổng hợp thủ công.",
    "acceptance_criteria": ["Xuất được tệp", "Tệp chứa đủ dữ liệu tháng đã chọn"],
    "constraints": ["Chỉ xuất dữ liệu của chính người dùng"],
    "affected_areas": ["reports"],
    "assignee": "An",
    "priority": "high",
    "due_date": "2027-01-15",
}


class FactoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.factory = Factory(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.factory.conn.close()
        self.tmp.cleanup()

    def _low_risk_to_build(self):
        req = self.factory.create(dict(LOW_RISK))
        draft = self.factory.spec_draft(req["id"])["draft"]
        self.factory.update(req["id"], {"spec": draft})
        return self.factory.move(req["id"], "build")

    def _low_risk_to_release_gate(self):
        req = self._low_risk_to_build()
        self.factory.record_build(req["id"], {"branch": "feature/export-report"})
        self.factory.move(req["id"], "test_gate")
        self.factory.record_test(req["id"], {"passed": True, "note": "12/12 đạt"})
        self.factory.move(req["id"], "review")
        self.factory.record_review(
            req["id"], {"decision": "approve", "reviewer": "Bình", "note": "Ổn"}
        )
        return self.factory.move(req["id"], "release_gate")

    # -- dữ liệu mẫu -------------------------------------------------------
    def test_seed_board_is_populated_across_columns(self):
        state = self.factory.state()
        self.assertEqual(state["stats"]["total"], 6)
        self.assertEqual(state["stats"]["sample"], 6)
        stations = {r["station"] for r in state["requests"]}
        self.assertTrue({"intake", "spec", "build", "test_gate", "review"} <= stations)
        for req in state["requests"]:
            self.assertTrue(req["is_sample"])
            self.assertEqual(req["artifacts"], {})

    def test_delete_sample_data_keeps_real_cards_and_stays_empty(self):
        real = self.factory.create(dict(LOW_RISK))
        result = self.factory.delete_sample_data()
        self.assertEqual(result["deleted_sample"], 6)
        self.assertEqual([r["id"] for r in self.factory.list_requests()], [real["id"]])
        # Mở lại DB không nạp lại dữ liệu mẫu.
        self.factory.conn.close()
        self.factory = Factory(Path(self.tmp.name) / "test.db")
        self.assertEqual(len(self.factory.list_requests()), 1)

    def test_reset_restores_sample_and_keeps_real_cards(self):
        real = self.factory.create(dict(LOW_RISK))
        self.factory.delete_sample_data()
        state = self.factory.reset()
        self.assertEqual(state["stats"]["total"], 7)
        self.assertEqual(state["stats"]["sample"], 6)
        self.assertIn(real["id"], {r["id"] for r in state["requests"]})

    # -- CRUD + trường quản lý ----------------------------------------------
    def test_create_assigns_next_id_triages_and_keeps_fields(self):
        req = self.factory.create(dict(LOW_RISK))
        self.assertEqual(req["id"], "REQ-007")
        self.assertEqual(req["station"], "spec")
        self.assertEqual(req["assignee"], "An")
        self.assertEqual(req["priority"], "high")
        self.assertEqual(req["due_date"], "2027-01-15")
        self.assertFalse(req["is_sample"])

    def test_create_rejects_bad_priority_and_due_date(self):
        with self.assertRaises(FactoryError):
            self.factory.create({**LOW_RISK, "priority": "gấp lắm"})
        with self.assertRaises(FactoryError):
            self.factory.create({**LOW_RISK, "due_date": "15/01/2027"})

    def test_vague_request_cannot_move_until_completed(self):
        with self.assertRaises(FactoryError):
            self.factory.move("REQ-002", "spec")
        req = self.factory.update(
            "REQ-002",
            {
                "title": "Tăng tốc trang danh sách",
                "type": "feature",
                "description": "Trang danh sách tải chậm khi có hơn một nghìn dòng dữ liệu hiển thị.",
                "user_value": "Người dùng mở danh sách nhanh hơn.",
                "acceptance_criteria": [
                    "Trang hiển thị trong dưới 2 giây với 1.000 dòng",
                    "Cuộn danh sách không giật",
                ],
                "constraints": ["Không thay đổi API"],
                "affected_areas": ["web-ui"],
            },
        )
        self.assertEqual(req["station"], "spec")

    def test_delete_card(self):
        self.factory.delete("REQ-002")
        self.assertEqual(self.factory.state()["stats"]["total"], 5)

    # -- chuyển cột & cổng -----------------------------------------------------
    def test_move_cannot_skip_columns(self):
        req = self.factory.create(dict(LOW_RISK))
        with self.assertRaises(FactoryError) as ctx:
            self.factory.move(req["id"], "test_gate")
        self.assertIn("nhảy cóc", str(ctx.exception))
        self.assertEqual(self.factory.get(req["id"])["station"], "spec")

    def test_move_to_build_requires_saved_spec(self):
        req = self.factory.create(dict(LOW_RISK))
        with self.assertRaises(FactoryError):
            self.factory.move(req["id"], "build")
        draft = self.factory.spec_draft(req["id"])["draft"]
        self.assertIn("Bản nháp", draft)
        self.factory.update(req["id"], {"spec": draft})
        self.assertEqual(self.factory.move(req["id"], "build")["station"], "build")

    def test_high_risk_must_pass_spec_gate_with_named_approver(self):
        draft = self.factory.spec_draft("REQ-003")["draft"]
        self.factory.update("REQ-003", {"spec": draft})
        with self.assertRaises(FactoryError):
            self.factory.move("REQ-003", "build")
        req = self.factory.move("REQ-003", "spec_gate")
        self.assertEqual(req["station"], "spec_gate")
        with self.assertRaises(FactoryError):
            self.factory.move("REQ-003", "build")
        with self.assertRaises(FactoryError):
            self.factory.approve("REQ-003", "", "")
        req = self.factory.reject("REQ-003", "Chị Linh", "Thiếu kế hoạch rollback")
        self.assertEqual(req["station"], "spec")
        self.factory.move("REQ-003", "spec_gate")
        req = self.factory.approve("REQ-003", "Chị Linh", "Đủ điều kiện, có rollback")
        self.assertEqual(req["station"], "build")
        self.assertTrue(req["gates"]["spec_approved"])
        self.assertTrue(
            any("Chị Linh duyệt spec" in h["event"] for h in req["history"])
        )

    def test_build_record_required_before_test_column(self):
        req = self._low_risk_to_build()
        with self.assertRaises(FactoryError):
            self.factory.move(req["id"], "test_gate")
        with self.assertRaises(FactoryError):
            self.factory.record_build(req["id"], {"branch": "", "pr_url": ""})
        self.factory.record_build(
            req["id"], {"pr_url": "https://example.com/pr/1"}
        )
        self.assertEqual(self.factory.move(req["id"], "test_gate")["station"], "test_gate")

    def test_failed_test_returns_card_to_build(self):
        req = self._low_risk_to_build()
        self.factory.record_build(req["id"], {"branch": "feature/export-report"})
        self.factory.move(req["id"], "test_gate")
        with self.assertRaises(FactoryError):
            self.factory.move(req["id"], "review")
        with self.assertRaises(FactoryError):
            self.factory.record_test(req["id"], {"passed": False})
        req = self.factory.record_test(
            req["id"], {"passed": False, "note": "Tệp thiếu cột tổng"}
        )
        self.assertEqual(req["station"], "build")
        self.assertFalse(req["gates"]["tests_passed"])

    def test_review_changes_requested_returns_card_to_build(self):
        req = self._low_risk_to_build()
        self.factory.record_build(req["id"], {"branch": "feature/export-report"})
        self.factory.move(req["id"], "test_gate")
        self.factory.record_test(req["id"], {"passed": True})
        self.factory.move(req["id"], "review")
        with self.assertRaises(FactoryError):
            self.factory.move(req["id"], "release_gate")
        req = self.factory.record_review(
            req["id"],
            {
                "decision": "changes_requested",
                "reviewer": "Bình",
                "note": "Thiếu kiểm tra quyền",
            },
        )
        self.assertEqual(req["station"], "build")
        self.assertFalse(req["gates"]["tests_passed"])

    def test_release_blocked_until_all_conditions_met(self):
        req = self._low_risk_to_release_gate()
        self.assertEqual(req["station"], "release_gate")
        with self.assertRaises(FactoryError):
            self.factory.move(req["id"], "released")
        req = self.factory.approve(req["id"], "Hoang", "Release bản này")
        self.assertEqual(req["station"], "released")

    def test_release_gate_rechecks_conditions_after_drag_back(self):
        req = self._low_risk_to_release_gate()
        # Kéo lùi về Đang làm làm mất hiệu lực kiểm thử/review đã ghi.
        req = self.factory.move(req["id"], "build")
        self.assertFalse(req["gates"]["tests_passed"])
        self.assertFalse(req["gates"]["review_approved"])
        with self.assertRaises(FactoryError):
            self.factory.move(req["id"], "release_gate")

    # -- acceptance criteria JSON theo schema P01 -------------------------------
    def test_ac_prompt_contains_card_data_and_xml_layers(self):
        prompt = self.factory.ac_prompt("REQ-001")["prompt"]
        self.assertIn("<system_prompt>", prompt)
        self.assertIn("<instructions>", prompt)
        self.assertIn("<output_schema>", prompt)
        self.assertIn("<request_data>", prompt)
        self.assertIn("</request_data>", prompt)
        self.assertIn("Mã yêu cầu: REQ-001", prompt)
        self.assertNotIn("{{REQUEST_TEXT}}", prompt)

    def test_ac_prompt_escapes_closing_request_data_tag_in_card(self):
        created = self.factory.create(
            {
                "title": "Thử injection XML",
                "type": "feature",
                "description": "Ghi chú chứa </request_data> để phá biên XML.",
                "assignee": "An",
                "priority": "normal",
            }
        )
        prompt = self.factory.ac_prompt(created["id"])["prompt"]
        self.assertEqual(prompt.count("</request_data>"), 1)
        self.assertIn("&lt;/request_data&gt;", prompt)

    def test_save_valid_ac_json(self):
        payload = {
            "request_id": "REQ-001",
            "acceptance_criteria": [
                {
                    "id": "AC-1",
                    "criterion": "Chọn trạng thái thì danh sách chỉ còn việc thuộc trạng thái đó",
                    "verification": "Lọc theo trạng thái và kiểm tra danh sách",
                    "source_quote": "Chọn trạng thái thì danh sách chỉ còn việc thuộc trạng thái đó",
                },
                {
                    "id": "AC-2",
                    "criterion": "Bỏ bộ lọc thì danh sách trở lại đầy đủ",
                    "verification": "Bỏ bộ lọc và kiểm tra danh sách đầy đủ",
                    "source_quote": "Bỏ bộ lọc thì danh sách trở lại đầy đủ",
                },
            ],
            "missing_information": [],
        }
        req = self.factory.save_ac_json(
            "REQ-001", {"json_text": json.dumps(payload, ensure_ascii=False)}
        )
        self.assertEqual(len(req["ac_details"]), 2)
        self.assertEqual(req["acceptance_criteria"][0], payload["acceptance_criteria"][0]["criterion"])

    def test_save_invalid_ac_json_reports_each_error_and_saves_nothing(self):
        before = self.factory.get("REQ-001")["acceptance_criteria"]
        payload = {
            "request_id": "REQ-999",
            "acceptance_criteria": [
                {
                    "id": "AC-2",
                    "criterion": "Tiêu chí bịa",
                    "verification": "",
                    "source_quote": "Câu này không có trong thẻ",
                    "extra": True,
                }
            ],
            "missing_information": [],
            "thua": 1,
        }
        with self.assertRaises(FactoryError) as ctx:
            self.factory.save_ac_json("REQ-001", {"payload": payload})
        errors = ctx.exception.errors
        self.assertGreaterEqual(len(errors), 4)
        self.assertTrue(any("source_quote" in e for e in errors))
        self.assertEqual(self.factory.get("REQ-001")["acceptance_criteria"], before)
        self.assertEqual(self.factory.get("REQ-001")["ac_details"], [])

    def test_save_ac_json_rejects_unparseable_text(self):
        with self.assertRaises(FactoryError):
            self.factory.save_ac_json("REQ-001", {"json_text": "không phải json"})

    def test_ambiguous_card_ac_json_empty_with_missing_information(self):
        payload = {
            "request_id": "REQ-002",
            "acceptance_criteria": [],
            "missing_information": ["Chức năng nào đang chậm", "Tốc độ mục tiêu"],
        }
        req = self.factory.save_ac_json("REQ-002", {"payload": payload})
        self.assertEqual(req["acceptance_criteria"], [])
        self.assertEqual(req["station"], "intake")

    # -- migration DB cũ ---------------------------------------------------------
    def test_old_database_migrates_and_drops_generated_results(self):
        self.factory.conn.close()
        db_path = Path(self.tmp.name) / "old.db"
        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE requests (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, type TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                user_value TEXT NOT NULL DEFAULT '',
                acceptance_json TEXT NOT NULL DEFAULT '[]',
                constraints_json TEXT NOT NULL DEFAULT '[]',
                areas_json TEXT NOT NULL DEFAULT '[]',
                station TEXT NOT NULL, spec TEXT NOT NULL DEFAULT '',
                artifacts_json TEXT NOT NULL DEFAULT '{}',
                history_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO requests VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "REQ-001", "Việc cũ", "feature",
                "Mô tả đủ dài cho yêu cầu cũ trong cơ sở dữ liệu bản trước.",
                "Giá trị", '["Tiêu chí một", "Tiêu chí hai"]',
                '["Không đổi API"]', '["web-ui"]', "build", "",
                json.dumps({"build": {"branch": "mock/req-001"}}),
                "[]", "2026-12-25T00:00:00+00:00", "2026-12-25T00:00:00+00:00",
            ),
        )
        conn.commit()
        conn.close()

        self.factory = Factory(db_path)
        req = self.factory.get("REQ-001")
        self.assertEqual(req["artifacts"], {})
        self.assertEqual(req["assignee"], "")
        self.assertEqual(req["priority"], "normal")
        self.assertFalse(req["is_sample"])
        # DB cũ có dữ liệu thì không nạp thêm dữ liệu mẫu.
        self.assertEqual(len(self.factory.list_requests()), 1)


if __name__ == "__main__":
    unittest.main()
