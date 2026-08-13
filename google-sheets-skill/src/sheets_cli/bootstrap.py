"""Google Sheets Skill - read, write, and inspect Google Sheets.

Usage:
    python sheets_skill.py <command> --help
    Commands: inspect, write, append, clear, create, batch-update,
              add-sheet, delete-sheet, list, accounts, login, logout
    (get/read are deprecated aliases for inspect)
"""

import warnings

# Environmental noise only: Google libs warn about Python 3.9 EOL, and urllib3
# warns about LibreSSL. Must be installed before any google/urllib3 import
# (including the probe in _deps_available). Deliberately narrow — real errors
# and unrelated warnings still surface.
warnings.filterwarnings("ignore", category=FutureWarning, module=r"google\.")
warnings.filterwarnings(
    "ignore",
    message=r"urllib3 v2 only supports OpenSSL 1\.1\.1\+",
    module=r"urllib3",
)

import os
import subprocess
import sys
from pathlib import Path


def _find_skill_dir():
    # Works from src/sheets_cli/ (package) and the skill root (bundle): the
    # skill directory is the nearest ancestor containing SKILL.md.
    here = Path(__file__).resolve().parent
    probe = here
    while True:
        if (probe / "SKILL.md").exists():
            return probe
        if probe.parent == probe:
            return here
        probe = probe.parent


SKILL_DIR = _find_skill_dir()
VENV_DIR = SKILL_DIR / ".venv"
VENV_PYTHON = VENV_DIR / "bin" / "python3"
DEPS = [
    "google-auth",
    "google-auth-oauthlib",
    "google-auth-httplib2",
    "google-api-python-client",
]
_BOOTSTRAP_ENV = "SHEETS_SKILL_BOOTSTRAP"


def _deps_available():
    try:
        import googleapiclient  # noqa: F401
        import google_auth_oauthlib  # noqa: F401
        return True
    except ImportError:
        return False


def ensure_deps():
    """Self-bootstrap: if the Google libs are missing, set up a venv in the
    skill directory and re-exec under its interpreter."""
    if _deps_available():
        return
    attempts = int(os.environ.get(_BOOTSTRAP_ENV, "0"))
    if attempts >= 2:
        print("Error: Google API dependencies failed to install into "
              f"{VENV_DIR}. Delete that directory and re-run, or install "
              f"manually: {VENV_PYTHON} -m pip install {' '.join(DEPS)}",
              file=sys.stderr)
        sys.exit(1)
    if not VENV_PYTHON.exists():
        print(f"First run: creating {VENV_DIR} and installing Google API "
              "libraries (takes ~30s)...", file=sys.stderr)
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)
        subprocess.run([str(VENV_PYTHON), "-m", "pip", "install", "--quiet", *DEPS],
                       check=True)
    elif attempts:
        # Re-execed into the venv but imports still fail: repair the install
        subprocess.run([str(VENV_PYTHON), "-m", "pip", "install", "--quiet", *DEPS],
                       check=True)
    os.environ[_BOOTSTRAP_ENV] = str(attempts + 1)
    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON)] + sys.argv)


ensure_deps()
