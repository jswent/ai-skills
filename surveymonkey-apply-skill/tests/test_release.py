import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT / "src"))

from smapply_cli.spec import list_tags  # noqa: E402


REFERENCE_TAGS = {
    "authentication-and-transport.md": {"Tokens"},
    "applications-tasks-files-and-notes.md": {"Applications"},
    "programs-stages-tasks-and-custom-fields.md": {
        "Programs",
        "Stages",
        "Tasks",
        "Custom Fields",
    },
    "users-organizations-eligibility-and-uis.md": {
        "Users",
        "Organizations",
        "User Eligibility",
        "Organization Eligibility",
        "User Information System",
    },
    "reviews-teams-and-assignments.md": {
        "Assignments",
        "Reviews",
        "Review Teams",
    },
    "reports-activity-and-logging.md": {"Reports", "Activity", "Logging"},
    "financial-management.md": {
        "Financial Transactions",
        "Funds",
        "Program Fund Budgets",
        "Application Awards",
        "Payments",
    },
    "schemas-and-openapi.md": set(),
}


class ReleaseTests(unittest.TestCase):
    def is_export_ignored(self, path):
        relative = path.relative_to(REPO_ROOT)
        candidates = [relative]
        parent = relative.parent
        skill_root = ROOT.relative_to(REPO_ROOT)
        while parent != skill_root and parent != Path("."):
            candidates.append(parent)
            parent = parent.parent
        candidates.append(skill_root)
        for candidate in candidates:
            result = subprocess.run(
                ["git", "check-attr", "export-ignore", "--", candidate.as_posix()],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            if result.stdout.rstrip().endswith(": set"):
                return True
        return False

    def test_every_live_tag_routes_to_exactly_one_reference(self):
        live = {item["name"] for item in list_tags()}
        routed = set()
        for filename, tags in REFERENCE_TAGS.items():
            self.assertTrue((ROOT / "references" / filename).is_file())
            self.assertIn("references/" + filename, (ROOT / "SKILL.md").read_text())
            self.assertTrue(routed.isdisjoint(tags), "tag routed more than once")
            routed.update(tags)
        self.assertEqual(live, routed)

    def test_working_tree_release_allowlist(self):
        expected = {"SKILL.md", "smapply_skill.py"}
        expected.update("references/" + name for name in REFERENCE_TAGS)
        shipped = set()
        for path in ROOT.rglob("*"):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            relative_repo = path.relative_to(REPO_ROOT).as_posix()
            ignored = subprocess.run(
                ["git", "check-ignore", "-q", "--", relative_repo],
                cwd=REPO_ROOT,
            )
            if ignored.returncode == 0:
                continue
            if not self.is_export_ignored(path):
                shipped.add(path.relative_to(ROOT).as_posix())
        self.assertEqual(shipped, expected)


if __name__ == "__main__":
    unittest.main()
