import subprocess
import sys
from pathlib import Path

import build

SKILL_ROOT = Path(__file__).resolve().parent.parent
VENV_PYTHON = SKILL_ROOT / ".venv" / "bin" / "python3"


def test_bundle_compiles():
    text = build.bundle()
    compile(text, "sheets_skill.py", "exec")


def test_bundle_is_deterministic():
    assert build.bundle() == build.bundle()


def test_bundle_starts_with_generated_header():
    text = build.bundle()
    lines = text.splitlines()
    assert lines[0] == "#!/usr/bin/env python3"
    assert "GENERATED FILE" in lines[1]


def test_bundle_has_no_relative_imports():
    assert "from ." not in build.bundle()


def test_committed_artifact_matches_bundle():
    committed = (SKILL_ROOT / "sheets_skill.py").read_text()
    assert committed == build.bundle(), \
        "sheets_skill.py is stale — run: python3 build.py"


def test_bundle_help_smoke():
    result = subprocess.run(
        [str(VENV_PYTHON), str(SKILL_ROOT / "sheets_skill.py"), "--help"],
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0
    assert "inspect" in result.stdout


def test_bundle_accounts_smoke():
    result = subprocess.run(
        [str(VENV_PYTHON), str(SKILL_ROOT / "sheets_skill.py"), "accounts"],
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0
    assert '"accounts"' in result.stdout
