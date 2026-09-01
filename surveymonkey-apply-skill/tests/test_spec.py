import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from smapply_cli._openapi import OPENAPI, OPENAPI_META  # noqa: E402
from smapply_cli.errors import CliError  # noqa: E402
from smapply_cli.spec import (  # noqa: E402
    describe_operation,
    get_schema,
    list_operations,
    list_schemas,
    match_operation,
    normalize_api_path,
)


class SpecTests(unittest.TestCase):
    def test_snapshot_matches_generated_module(self):
        self.assertEqual(OPENAPI, json.loads((ROOT / "schema" / "openapi.json").read_text()))
        self.assertEqual(
            OPENAPI_META,
            json.loads((ROOT / "schema" / "provenance.json").read_text()),
        )

    def test_expected_inventory(self):
        self.assertEqual(len(list_operations()), 107)
        self.assertEqual(len(list_schemas()), 122)
        self.assertEqual(len(list_operations(tag="Reports")), 10)

    def test_matches_concrete_path_to_template(self):
        match = match_operation("PATCH", "/api/applications/42/tasks/7")
        self.assertIsNotNone(match)
        self.assertEqual(match[0], "/api/applications/{id}/tasks/{task_id}/")

    def test_describe_merges_path_parameters(self):
        value = describe_operation("GET", "/api/organizations/3/members/9/")
        names = {(item["in"], item["name"]) for item in value["parameters"]}
        self.assertIn(("path", "organization_id"), names)
        self.assertIn(("path", "id"), names)

    def test_resolve_schema_preserves_recursive_ref(self):
        value = get_schema("Program", resolve_depth=2)
        self.assertEqual(value["name"], "Program")
        self.assertIn("properties", value["schema"])

    def test_yaml_string_enums_remain_strings(self):
        predicate = OPENAPI["components"]["schemas"]["ReportFilterItem"]["properties"][
            "predicate"
        ]
        self.assertIn("yes", predicate["enum"])
        self.assertIn("no", predicate["enum"])
        self.assertNotIn(True, predicate["enum"])

    def test_rejects_absolute_and_non_api_paths(self):
        with self.assertRaises(CliError):
            normalize_api_path("https://evil.example/api/users/")
        with self.assertRaises(CliError):
            normalize_api_path("/admin/users/")
        for value in (
            "/api/../admin/",
            "/api/%2e%2e/admin/",
            "/api/%252e%252e/admin/",
            "/api/users/1%2Fadmin/",
            "/api/users/1%252Fadmin/",
            "/api//o/token/",
            "/api/users/?admin=true",
        ):
            with self.subTest(value=value), self.assertRaises(CliError):
                normalize_api_path(value)


if __name__ == "__main__":
    unittest.main()
