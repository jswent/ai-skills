import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import smapply_cli.cli as cli_module  # noqa: E402
from smapply_cli.cli import main  # noqa: E402
from smapply_cli.config import Profile  # noqa: E402


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(argv)
        return code, json.loads(output.getvalue())

    def test_mutating_dry_run_needs_no_credentials_or_confirmation(self):
        code, value = self.run_cli(
            [
                "request",
                "PATCH",
                "/api/applications/7/",
                "--body",
                '{"title":"Updated"}',
                "--dry-run",
            ]
        )
        self.assertEqual(code, 0)
        self.assertTrue(value["dry_run"])
        self.assertTrue(value["mutating"])

    def test_argument_errors_are_json_not_argparse_exit(self):
        code, value = self.run_cli(["request", "TRACE", "/api/programs/"])
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "invalid_arguments")

    def test_live_mutation_requires_explicit_confirmation(self):
        code, value = self.run_cli(
            ["request", "DELETE", "/api/applications/7/"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "mutation_not_confirmed")

    def test_unknown_operation_requires_override_even_in_dry_run(self):
        code, value = self.run_cli(
            ["request", "GET", "/api/future-resource/", "--dry-run"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "unknown_operation")

    def test_auth_header_cannot_be_overridden(self):
        code, value = self.run_cli(
            [
                "request",
                "GET",
                "/api/programs/",
                "--header",
                "Authorization: stolen",
                "--dry-run",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "forbidden_header")

    def test_routing_and_method_override_headers_are_forbidden(self):
        for header in (
            "Forwarded: for=192.0.2.1",
            "X-Real-IP: 192.0.2.1",
            "X-HTTP-Method-Override: DELETE",
            "X-Original-URL: /api/users/",
        ):
            with self.subTest(header=header):
                code, value = self.run_cli(
                    [
                        "request",
                        "GET",
                        "/api/programs/",
                        "--header",
                        header,
                        "--dry-run",
                    ]
                )
                self.assertEqual(code, 1)
                self.assertEqual(value["error"]["code"], "forbidden_header")

    def test_documented_apply_header_is_allowed(self):
        code, value = self.run_cli(
            [
                "request",
                "PATCH",
                "/api/applications/7/stages/3/",
                "--header",
                "apply-automations: full",
                "--body",
                '{"state":0}',
                "--dry-run",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(value["headers"], {"apply-automations": "full"})

    def test_generic_request_cannot_bypass_managed_token_commands(self):
        code, value = self.run_cli(
            ["request", "POST", "/api/o/token/", "--dry-run"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "managed_auth_endpoint")

    def test_dry_run_summarizes_and_optionally_shows_json_body(self):
        code, value = self.run_cli(
            [
                "request",
                "PATCH",
                "/api/applications/7/tasks/3/",
                "--body",
                '{"status":3}',
                "--dry-run",
                "--show-body",
                "--profile",
                "production",
            ]
        )
        self.assertEqual(code, 0)
        self.assertEqual(value["body"], {"status": 3})
        self.assertEqual(value["body_summary"]["top_level_keys"], ["status"])
        self.assertEqual(len(value["body_summary"]["transmitted_sha256"]), 64)
        self.assertEqual(value["content_type"], "application/json")
        self.assertEqual(value["profile"], "production")
        self.assertEqual(value["validation"]["errors"], [])

    def test_advisory_schema_catches_wrong_shape_and_enums(self):
        cases = [
            (
                [
                    "request",
                    "PATCH",
                    "/api/applications/7/tasks/3/",
                    "--body",
                    "[]",
                    "--dry-run",
                ],
                "schema_validation_failed",
            ),
            (
                [
                    "request",
                    "PATCH",
                    "/api/applications/7/tasks/3/",
                    "--body",
                    '{"status":99}',
                    "--dry-run",
                ],
                "schema_validation_failed",
            ),
            (
                [
                    "request",
                    "POST",
                    "/api/reportsjobs/",
                    "--body",
                    '{"id":9,"format":"pdf"}',
                    "--dry-run",
                ],
                "schema_validation_failed",
            ),
        ]
        for argv, expected in cases:
            with self.subTest(argv=argv):
                code, value = self.run_cli(argv)
                self.assertEqual(code, 1)
                self.assertEqual(value["error"]["code"], expected)

    def test_schema_mismatch_requires_visible_override(self):
        code, value = self.run_cli(
            [
                "request",
                "PATCH",
                "/api/applications/7/tasks/3/",
                "--body",
                '{"status":99}',
                "--dry-run",
                "--allow-schema-mismatch",
            ]
        )
        self.assertEqual(code, 0)
        self.assertTrue(value["validation"]["errors"])

    def test_json_null_is_visible_and_not_confused_with_no_body(self):
        code, value = self.run_cli(
            [
                "request",
                "PATCH",
                "/api/applications/7/tasks/3/",
                "--body",
                "null",
                "--dry-run",
                "--show-body",
                "--allow-schema-mismatch",
            ]
        )
        self.assertEqual(code, 0)
        self.assertIsNone(value["body"])
        self.assertEqual(value["body_summary"]["json_type"], "NoneType")
        self.assertTrue(value["validation"]["errors"])

    def test_dry_run_rejects_unexecutable_output_and_pagination_combinations(self):
        cases = [
            [
                "request",
                "POST",
                "/api/reportsjobs/",
                "--body",
                '{"id":9,"format":"csv"}',
                "--output",
                "/tmp/report",
                "--dry-run",
            ],
            [
                "request",
                "POST",
                "/api/reportsjobs/",
                "--body",
                '{"id":9,"format":"csv"}',
                "--all-pages",
                "--dry-run",
            ],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                code, _value = self.run_cli(argv)
                self.assertEqual(code, 1)

    def test_all_pages_exposes_preserved_page_metadata(self):
        aggregated = {
            "results": [{"id": 1}],
            "page_metadata": [
                {
                    "count": 1,
                    "filters_applied": {"name": "Test"},
                    "next": None,
                }
            ],
            "pagination": {
                "pages": 1,
                "result_count": 1,
                "response_bytes": 128,
                "per_page": 25,
                "previous": None,
                "next": None,
            },
        }
        profile = Profile(
            name="default",
            server="https://tenant.smapply.io",
            access_token="secret",
        )
        with patch.object(cli_module, "load_profile", return_value=profile), patch.object(
            cli_module, "paginate", return_value=aggregated
        ):
            code, value = self.run_cli(
                ["request", "GET", "/api/programs/", "--all-pages"]
            )
        self.assertEqual(code, 0)
        self.assertEqual(value["data"], [{"id": 1}])
        self.assertEqual(
            value["page_metadata"][0]["filters_applied"], {"name": "Test"}
        )

    def test_file_backed_query_is_redacted_but_hashed(self):
        with tempfile.TemporaryDirectory() as temp:
            query_file = Path(temp) / "query.json"
            query_file.write_text('{"email":"sensitive@example.com"}')
            code, value = self.run_cli(
                [
                    "request",
                    "GET",
                    "/api/users/",
                    "--query-json-file",
                    str(query_file),
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIsNone(value["query"])
        self.assertEqual(value["query_source"], "file")
        self.assertEqual(value["query_summary"]["keys"], ["email"])
        self.assertEqual(len(value["query_summary"]["source_file_sha256"]), 64)
        self.assertEqual(len(value["query_summary"]["encoded_query_sha256"]), 64)

    def test_encoded_query_size_is_bounded(self):
        code, value = self.run_cli(
            [
                "request",
                "GET",
                "/api/applications/",
                "--query",
                json.dumps({"title": "x" * (33 * 1024)}),
                "--dry-run",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "invalid_query")

    def test_unpaired_surrogate_query_is_rejected_without_traceback(self):
        code, value = self.run_cli(
            [
                "request",
                "GET",
                "/api/applications/",
                "--query",
                '{"title":"\\ud800"}',
                "--dry-run",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "invalid_query")

    def test_nonstandard_json_numbers_are_rejected(self):
        for flag in ("--query", "--body"):
            for value in ('{"value":NaN}', '{"value":1e400}'):
                with self.subTest(flag=flag, value=value):
                    code, result = self.run_cli(
                        [
                            "request",
                            "PATCH" if flag == "--body" else "GET",
                            "/api/applications/7/" if flag == "--body" else "/api/applications/",
                            flag,
                            value,
                            "--dry-run",
                        ]
                    )
                    self.assertEqual(code, 1)
                    self.assertEqual(result["error"]["code"], "invalid_json")

    def test_excessively_nested_json_is_rejected_without_traceback(self):
        nested = "[" * 1100 + "0" + "]" * 1100
        code, result = self.run_cli(
            [
                "request",
                "PATCH",
                "/api/applications/7/",
                "--body",
                nested,
                "--dry-run",
            ]
        )
        self.assertEqual(code, 1)
        self.assertEqual(result["error"]["code"], "invalid_json")

    def test_apply_headers_reject_case_insensitive_duplicates_and_bad_values(self):
        cases = [
            ["--header", "apply-notify: false", "--header", "Apply-Notify: true"],
            ["--header", "apply-notify: yes"],
            ["--header", "apply-automations: partial"],
            ["--header", "apply-notify-message: hello"],
        ]
        for extra in cases:
            with self.subTest(extra=extra):
                code, result = self.run_cli(
                    ["request", "GET", "/api/programs/", *extra, "--dry-run"]
                )
                self.assertEqual(code, 1)
                self.assertEqual(result["error"]["code"], "invalid_header")

    def test_raw_json_file_cannot_bypass_schema_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            body_file = Path(temp) / "bad.json"
            body_file.write_text('{"format":"pdf"}')
            code, value = self.run_cli(
                [
                    "request",
                    "POST",
                    "/api/reportsjobs/",
                    "--body-file",
                    str(body_file),
                    "--content-type",
                    "application/json",
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "schema_validation_failed")
        self.assertTrue(value["error"]["details"]["errors"])

    def test_raw_body_default_content_type_mismatch_is_visible(self):
        with tempfile.TemporaryDirectory() as temp:
            body_file = Path(temp) / "body.json"
            body_file.write_text('{"id":9,"format":"csv"}')
            code, value = self.run_cli(
                [
                    "request",
                    "POST",
                    "/api/reportsjobs/",
                    "--body-file",
                    str(body_file),
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 1)
        self.assertEqual(value["error"]["code"], "schema_validation_failed")
        self.assertEqual(
            value["error"]["details"]["request"]["content_type"],
            "application/octet-stream",
        )

    def test_raw_and_multipart_content_types_pass_dry_run(self):
        with tempfile.TemporaryDirectory() as temp:
            upload = Path(temp) / "upload.txt"
            upload.write_text("hello")
            raw_code, raw = self.run_cli(
                [
                    "request",
                    "POST",
                    "/api/uisimports/",
                    "--body-file",
                    str(upload),
                    "--content-type",
                    "application/octet-stream",
                    "--dry-run",
                ]
            )
            multipart_code, multipart = self.run_cli(
                [
                    "request",
                    "POST",
                    "/api/applications/7/tasks/3/files/",
                    "--multipart-file",
                    "file=" + str(upload),
                    "--dry-run",
                ]
            )
        self.assertEqual(raw_code, 0, raw)
        self.assertEqual(raw["content_type"], "application/octet-stream")
        self.assertEqual(multipart_code, 0, multipart)
        self.assertTrue(multipart["content_type"].startswith("multipart/form-data;"))
        self.assertEqual(multipart["body_summary"]["source_file_bytes"], 5)
        self.assertEqual(multipart["body_summary"]["field"], "file")

    def test_numeric_controls_are_finite_and_bounded(self):
        for flag, value in (
            ("--timeout", "nan"),
            ("--timeout", "inf"),
            ("--timeout", "301"),
            ("--retries", "6"),
            ("--max-pages", "1001"),
        ):
            with self.subTest(flag=flag, value=value):
                code, _result = self.run_cli(
                    [
                        "request",
                        "GET",
                        "/api/programs/",
                        flag,
                        value,
                        "--dry-run",
                    ]
                )
                self.assertEqual(code, 1)

    def test_dry_run_exposes_scope_and_overwrite_controls(self):
        code, value = self.run_cli(
            [
                "request",
                "GET",
                "/api/reports/9/download/",
                "--output",
                "/tmp/report.csv",
                "--force-output",
                "--max-download-bytes",
                "2048",
                "--timeout",
                "12",
                "--retries",
                "4",
                "--dry-run",
            ]
        )
        self.assertEqual(code, 0, value)
        self.assertTrue(value["force_output"])
        self.assertEqual(value["max_download_bytes"], 2048)
        self.assertEqual(value["limits"]["timeout_seconds"], 12)
        self.assertEqual(value["limits"]["safe_retries"], 4)


if __name__ == "__main__":
    unittest.main()
