import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from smapply_cli.validation import validate_request_body  # noqa: E402


class ValidationTests(unittest.TestCase):
    def test_verified_report_job_fields_are_required(self):
        value = validate_request_body(
            "POST",
            "/api/reportsjobs/",
            {"id": 9},
            body_present=True,
            json_body_present=True,
        )
        self.assertTrue(any(item["path"] == "$.format" for item in value["errors"]))

    def test_verified_application_state_addition_allows_trashed(self):
        value = validate_request_body(
            "POST",
            "/api/applications/",
            {"state": 4},
            body_present=True,
            json_body_present=True,
        )
        self.assertEqual(value["errors"], [])

    def test_required_body_is_detected(self):
        value = validate_request_body(
            "POST", "/api/reportsjobs/", None, body_present=False
        )
        self.assertTrue(value["errors"])

    def test_body_on_operation_without_request_body_is_rejected(self):
        value = validate_request_body(
            "GET",
            "/api/programs/",
            {"unexpected": True},
            body_present=True,
            json_body_present=True,
            content_type="application/json",
        )
        self.assertTrue(
            any("does not declare a request body" in item["message"] for item in value["errors"])
        )


if __name__ == "__main__":
    unittest.main()
