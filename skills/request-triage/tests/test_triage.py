import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from triage import TriageError, render_markdown, triage_request  # noqa: E402


def complete_request(**overrides):
    request = {
        "id": "REQ-001",
        "title": "Thêm bộ lọc trạng thái cho danh sách công việc",
        "type": "feature",
        "description": "Người dùng cần lọc danh sách công việc theo trạng thái để tìm nhanh việc đang chờ xử lý.",
        "user_value": "Giảm thời gian tìm việc trong danh sách dài.",
        "acceptance_criteria": [
            "Chọn trạng thái thì danh sách chỉ còn việc thuộc trạng thái đó",
            "Bỏ bộ lọc thì danh sách trở lại đầy đủ",
        ],
        "constraints": ["Không thay đổi API hiện có"],
        "affected_areas": ["web-ui"],
    }
    request.update(overrides)
    return request


class TriageRequestTest(unittest.TestCase):
    def test_complete_low_risk_request_is_ready_for_spec(self):
        result = triage_request(complete_request())
        self.assertEqual(result["decision"], "ready-for-spec")
        self.assertEqual(result["gate"], "auto")
        self.assertEqual(result["completeness_score"], 100)

    def test_vague_request_needs_info(self):
        result = triage_request(
            {"id": "REQ-002", "title": "Làm cho nhanh hơn", "type": "feature"}
        )
        self.assertEqual(result["decision"], "needs-info")
        self.assertEqual(result["next_station"], "intake")
        self.assertTrue(result["missing_information"])

    def test_auth_and_payment_require_human_spec_review(self):
        result = triage_request(
            complete_request(
                title="Đổi luồng auth và payment",
                description="Cập nhật authentication và payment cho trang thanh toán của người dùng đăng nhập.",
                affected_areas=["auth", "billing", "web-ui"],
            )
        )
        self.assertEqual(result["decision"], "spec-review")
        self.assertEqual(result["gate"], "human")
        self.assertGreaterEqual(result["risk_score"], 70)

    def test_bug_with_enough_detail_can_proceed(self):
        result = triage_request(complete_request(type="bug"))
        self.assertEqual(result["decision"], "ready-for-spec")

    def test_invalid_type_is_rejected(self):
        with self.assertRaises(TriageError):
            triage_request(complete_request(type="idea"))

    def test_markdown_report_contains_gate_decision(self):
        report = render_markdown(triage_request(complete_request()))
        self.assertIn("ready-for-spec", report)
        self.assertIn("Thông tin còn thiếu", report)


if __name__ == "__main__":
    unittest.main()
