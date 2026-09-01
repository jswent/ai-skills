import importlib.util
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "update_openapi.py"
SPEC = importlib.util.spec_from_file_location("smapply_update_openapi", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class UpdateOpenApiTests(unittest.TestCase):
    def test_provenance_url_must_be_public_and_credential_free(self):
        rejected = (
            "http://smapply.io/api/openapi.yaml",
            "https://user:secret@smapply.io/api/openapi.yaml",
            "https://smapply.io/api/openapi.yaml?token=secret",
            "https://smapply.io/api/openapi.yaml#fragment",
        )
        for value in rejected:
            with self.subTest(value=value), self.assertRaises(SystemExit):
                MODULE._validate_public_source_url(value)
        self.assertEqual(
            MODULE._validate_public_source_url("https://smapply.io/api/openapi.yaml"),
            "https://smapply.io/api/openapi.yaml",
        )


if __name__ == "__main__":
    unittest.main()
