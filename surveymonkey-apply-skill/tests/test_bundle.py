import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build  # noqa: E402


class BundleTests(unittest.TestCase):
    def test_bundle_is_deterministic_and_current(self):
        first = build.bundle()
        self.assertEqual(first, build.bundle())
        self.assertEqual(first, (ROOT / "smapply_skill.py").read_text())

    def test_bundle_has_generated_header_and_compiles(self):
        artifact = build.bundle()
        self.assertTrue(artifact.startswith("#!/usr/bin/env python3\n# GENERATED FILE"))
        compile(artifact, "smapply_skill.py", "exec")

    def test_bundle_help_smoke(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "smapply_skill.py"), "--help"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("operations", result.stdout)

    def test_bundle_offline_spec_smoke(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "smapply_skill.py"), "spec-info"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"operation_count": 107', result.stdout)


if __name__ == "__main__":
    unittest.main()
