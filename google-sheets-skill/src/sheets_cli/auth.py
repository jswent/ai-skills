"""OAuth credentials, token store, service construction, API error mapping."""
import json
import os
import sys

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from .bootstrap import SKILL_DIR

TOKENS_DIR = SKILL_DIR / "tokens"
CREDENTIALS_FILE = SKILL_DIR / "credentials.json"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
    # Connected Sheets requests (refreshDataSource, dataSourceTable,
    # addDataSource) execute as the signed-in user and require this scope.
    "https://www.googleapis.com/auth/bigquery.readonly",
]


class CliError(Exception):
    """Carries a JSON payload for the CLI to print before exiting 1."""

    def __init__(self, payload):
        super().__init__(payload.get("error", "error"))
        self.payload = payload


def api_error_payload(error):
    """Map a googleapiclient HttpError to the CLI's JSON error shape."""
    status = getattr(getattr(error, "resp", None), "status", None)
    try:
        detail = json.loads(error.content).get("error", {}).get("message", "")
    except Exception:
        detail = str(error)
    messages = {
        404: "Spreadsheet not found",
        403: "Permission denied (check account / re-run login)",
        400: "Invalid request",
    }
    payload = {"error": messages.get(status, f"Sheets API error {status}")}
    if detail:
        payload["detail"] = detail
    return payload


def _ensure_tokens_dir():
    TOKENS_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(TOKENS_DIR, 0o700)


def _save_token(path, creds):
    _ensure_tokens_dir()
    path.write_text(creds.to_json())
    os.chmod(path, 0o600)


_ensure_tokens_dir()


def get_credentials_file():
    if CREDENTIALS_FILE.exists():
        return CREDENTIALS_FILE

    print("\n" + "=" * 60)
    print("FIRST-TIME SETUP")
    print("=" * 60)
    print("\nYou need Google OAuth credentials:")
    print("1. Go to: https://console.cloud.google.com")
    print("2. Enable the Google Sheets API AND the Google Drive API")
    print("3. OAuth consent screen: External, Testing mode, add yourself as test user")
    print("4. Credentials -> Create OAuth client ID (Desktop app)")
    print("5. Download JSON and save as:")
    print(f"   {CREDENTIALS_FILE}")
    print("=" * 60 + "\n")
    sys.exit(1)


def get_token_path(account=None):
    if account:
        safe = "".join(c if c.isalnum() or c in ".-_" else "_" for c in account)
        return TOKENS_DIR / f"token_{safe}.json"
    tokens = list(TOKENS_DIR.glob("token_*.json"))
    return tokens[0] if tokens else TOKENS_DIR / "token_default.json"


def get_credentials(account=None):
    creds_file = get_credentials_file()
    token_path = get_token_path(account)
    creds = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), SCOPES)
            try:
                # port=0: any free loopback port (Desktop OAuth clients allow all).
                # Timeout so an abandoned browser login fails instead of hanging.
                creds = flow.run_local_server(port=0, timeout_seconds=180)
            except Exception as e:
                print(json.dumps({"error": f"OAuth login failed: {e}"}))
                sys.exit(1)
        _save_token(token_path, creds)

    return creds


def get_service(account=None):
    creds = get_credentials(account)
    return build("sheets", "v4", credentials=creds)


def get_drive_service(account=None):
    creds = get_credentials(account)
    return build("drive", "v3", credentials=creds)
