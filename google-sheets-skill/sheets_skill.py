#!/usr/bin/env python3
"""
Google Sheets Skill - Read and write Google Sheets.

Usage:
    python sheets_skill.py list [--limit N] [--account EMAIL]
    python sheets_skill.py get SPREADSHEET_ID [--range RANGE] [--account EMAIL]
    python sheets_skill.py read SPREADSHEET_ID RANGE [--values-only] [--account EMAIL]
    python sheets_skill.py write SPREADSHEET_ID RANGE --values '[[...]]' [--force] [--account EMAIL]
    python sheets_skill.py append SPREADSHEET_ID RANGE --values '[[...]]' [--account EMAIL]
    python sheets_skill.py clear SPREADSHEET_ID RANGE [--force] [--account EMAIL]
    python sheets_skill.py create --title "Name" [--account EMAIL]
    python sheets_skill.py batch-update SPREADSHEET_ID --requests '[{...}]' [--account EMAIL]
    python sheets_skill.py add-sheet SPREADSHEET_ID --title "Sheet Name" [--account EMAIL]
    python sheets_skill.py delete-sheet SPREADSHEET_ID --sheet-id ID [--account EMAIL]
    python sheets_skill.py accounts
    python sheets_skill.py login [--account EMAIL]
    python sheets_skill.py logout [--account EMAIL]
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

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).parent
VENV_DIR = SKILL_DIR / ".venv"
VENV_PYTHON = VENV_DIR / "bin" / "python3"
DEPS = [
    "google-auth",
    "google-auth-oauthlib",
    "google-auth-httplib2",
    "google-api-python-client",
]
_BOOTSTRAP_ENV = "SHEETS_SKILL_BOOTSTRAP"


def _deps_available() -> bool:
    try:
        import googleapiclient  # noqa: F401
        import google_auth_oauthlib  # noqa: F401
        return True
    except ImportError:
        return False


def _ensure_deps():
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


_ensure_deps()

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

TOKENS_DIR = SKILL_DIR / "tokens"
CREDENTIALS_FILE = SKILL_DIR / "credentials.json"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
]

def _ensure_tokens_dir():
    TOKENS_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(TOKENS_DIR, 0o700)


def _save_token(path: Path, creds):
    _ensure_tokens_dir()
    path.write_text(creds.to_json())
    os.chmod(path, 0o600)


_ensure_tokens_dir()


def get_credentials_file() -> Path:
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


def get_token_path(account: str = None) -> Path:
    if account:
        safe = "".join(c if c.isalnum() or c in ".-_" else "_" for c in account)
        return TOKENS_DIR / f"token_{safe}.json"
    tokens = list(TOKENS_DIR.glob("token_*.json"))
    return tokens[0] if tokens else TOKENS_DIR / "token_default.json"


def get_credentials(account: str = None):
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


def get_service(account: str = None):
    creds = get_credentials(account)
    return build("sheets", "v4", credentials=creds)


def get_drive_service(account: str = None):
    creds = get_credentials(account)
    return build("drive", "v3", credentials=creds)


# Grid parsing (formula-aware reads and write preflight)

# Field mask keeps includeGridData responses small: per-cell display value and
# entered value only, no formatting metadata.
GRID_FIELDS = "sheets(data(startRow,startColumn,rowData(values(formattedValue,userEnteredValue))))"

GUARD_HINT = (
    "These cells are produced by a formula; overwriting them breaks it "
    "(writing into array-formula output causes #REF! in the anchor cell). "
    "Re-run with --force to overwrite anyway."
)


def _col_letter(index: int) -> str:
    letters = ""
    while index >= 0:
        letters = chr(index % 26 + ord("A")) + letters
        index = index // 26 - 1
    return letters


def _col_index(letters: str) -> int:
    index = 0
    for c in letters.upper():
        index = index * 26 + (ord(c) - ord("A") + 1)
    return index - 1


def _coalesce_cells(cells) -> list:
    # Merge (row, col) 0-based cells into per-column vertical runs: "B2", "B2:B4"
    by_col = {}
    for row, col in cells:
        by_col.setdefault(col, []).append(row)

    def run_ref(col, start, end):
        ref = f"{_col_letter(col)}{start + 1}"
        return ref if end == start else f"{ref}:{_col_letter(col)}{end + 1}"

    ranges = []
    for col in sorted(by_col):
        rows = sorted(by_col[col])
        start = prev = rows[0]
        for r in rows[1:]:
            if r == prev + 1:
                prev = r
                continue
            ranges.append(run_ref(col, start, prev))
            start = prev = r
        ranges.append(run_ref(col, start, prev))
    return ranges


def _parse_grid(result) -> dict:
    """Parse a spreadsheets.get(includeGridData) response into values, formula
    anchors, and computed (array-formula spill) cells.

    A cell with a formattedValue but no userEnteredValue is spill output from
    an ARRAYFORMULA/QUERY-style anchor elsewhere.
    """
    sheets = result.get("sheets") or []
    blocks = (sheets[0].get("data") or []) if sheets else []
    block = blocks[0] if blocks else {}
    row0 = block.get("startRow", 0)
    col0 = block.get("startColumn", 0)

    values = []
    formulas = {}
    spills = set()
    for r, row in enumerate(block.get("rowData") or []):
        cells = row.get("values") or []
        keep = len(cells)
        while keep and "formattedValue" not in cells[keep - 1] and "userEnteredValue" not in cells[keep - 1]:
            keep -= 1
        out_row = []
        for c in range(keep):
            cell = cells[c]
            out_row.append(cell.get("formattedValue", ""))
            entered = cell.get("userEnteredValue")
            if entered and "formulaValue" in entered:
                formulas[f"{_col_letter(col0 + c)}{row0 + r + 1}"] = entered["formulaValue"]
            elif entered is None and "formattedValue" in cell:
                spills.add((row0 + r, col0 + c))
        values.append(out_row)
    while values and not values[-1]:
        values.pop()

    return {"values": values, "formulas": formulas, "computed": _coalesce_cells(spills)}


def _expand_write_range(range_str: str, nrows: int, ncols: int) -> str:
    """Rectangle a values.update actually affects: anchor cell + payload size.

    Data is written starting at the range's top-left regardless of any end
    bound, so the given bound is ignored in favor of the payload dimensions.
    """
    sheet, sep, cell = range_str.rpartition("!")
    if not sep:
        cell = range_str
        sheet = ""
    start = cell.split(":", 1)[0].upper()
    m = re.fullmatch(r"([A-Z]{1,3})?([0-9]+)?", start)
    valid = bool(m and (m.group(1) or m.group(2)))
    if not sep and not valid:
        sheet = range_str  # bare sheet name, anchor at A1
    c0 = _col_index(m.group(1)) if valid and m.group(1) else 0
    r0 = int(m.group(2)) - 1 if valid and m.group(2) else 0
    prefix = f"{sheet}!" if sheet else ""
    return f"{prefix}{_col_letter(c0)}{r0 + 1}:{_col_letter(c0 + ncols - 1)}{r0 + nrows}"


def _preflight(service, spreadsheet_id: str, target_range: str):
    """Return an error dict if the target range contains formulas or
    array-formula output, else None."""
    result = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        ranges=[target_range],
        includeGridData=True,
        fields=GRID_FIELDS,
    ).execute()
    parsed = _parse_grid(result)
    if not parsed["formulas"] and not parsed["computed"]:
        return None
    return {
        "error": "Target range contains formulas or array-formula output",
        "formulas": parsed["formulas"],
        "computed": parsed["computed"],
        "hint": GUARD_HINT,
    }


# Commands

def cmd_accounts(args):
    accounts = []
    for f in TOKENS_DIR.glob("token_*.json"):
        accounts.append({"name": f.stem.replace("token_", ""), "file": str(f)})
    print(json.dumps({"accounts": accounts}, indent=2))


def cmd_login(args):
    creds = get_credentials(args.account)
    print(json.dumps({"success": True, "account": args.account or "default"}, indent=2))


def cmd_logout(args):
    path = get_token_path(args.account)
    if path.exists():
        path.unlink()
        print(json.dumps({"success": True}))
    else:
        print(json.dumps({"error": "Account not found"}))


def cmd_list(args):
    drive = get_drive_service(args.account)
    results = drive.files().list(
        q="mimeType='application/vnd.google-apps.spreadsheet'",
        pageSize=args.limit,
        fields="files(id, name, modifiedTime, webViewLink)"
    ).execute()
    files = results.get("files", [])
    print(json.dumps({"spreadsheets": files, "count": len(files)}, indent=2))


def cmd_get(args):
    service = get_service(args.account)
    result = service.spreadsheets().get(
        spreadsheetId=args.spreadsheet_id,
        ranges=[args.range] if args.range else None
    ).execute()

    sheets = [{
        "sheetId": s["properties"]["sheetId"],
        "title": s["properties"]["title"],
        "index": s["properties"]["index"],
        "rowCount": s["properties"]["gridProperties"]["rowCount"],
        "columnCount": s["properties"]["gridProperties"]["columnCount"],
    } for s in result.get("sheets", [])]

    print(json.dumps({
        "spreadsheetId": result.get("spreadsheetId"),
        "title": result.get("properties", {}).get("title"),
        "url": result.get("spreadsheetUrl"),
        "sheets": sheets,
    }, indent=2))


def cmd_read(args):
    service = get_service(args.account)

    if args.values_only:
        result = service.spreadsheets().values().get(
            spreadsheetId=args.spreadsheet_id,
            range=args.range
        ).execute()
        values = result.get("values", [])
        print(json.dumps({
            "range": result.get("range"),
            "values": values,
            "rows": len(values),
            "cols": max(len(r) for r in values) if values else 0,
        }, indent=2))
        return

    result = service.spreadsheets().get(
        spreadsheetId=args.spreadsheet_id,
        ranges=[args.range],
        includeGridData=True,
        fields=GRID_FIELDS,
    ).execute()

    parsed = _parse_grid(result)
    values = parsed["values"]
    out = {
        "range": args.range,
        "values": values,
        "rows": len(values),
        "cols": max(len(r) for r in values) if values else 0,
    }
    if parsed["formulas"]:
        out["formulas"] = parsed["formulas"]
    if parsed["computed"]:
        out["computed"] = parsed["computed"]
    print(json.dumps(out, indent=2))


def cmd_write(args):
    service = get_service(args.account)
    values = json.loads(args.values)

    if not args.force and values:
        ncols = max((len(r) for r in values), default=0)
        if ncols:
            target = _expand_write_range(args.range, len(values), ncols)
            guard = _preflight(service, args.spreadsheet_id, target)
            if guard:
                print(json.dumps(guard, indent=2))
                sys.exit(1)

    result = service.spreadsheets().values().update(
        spreadsheetId=args.spreadsheet_id,
        range=args.range,
        valueInputOption="USER_ENTERED",
        body={"values": values}
    ).execute()

    print(json.dumps({
        "success": True,
        "updatedRange": result.get("updatedRange"),
        "updatedRows": result.get("updatedRows"),
        "updatedColumns": result.get("updatedColumns"),
        "updatedCells": result.get("updatedCells"),
    }, indent=2))


def cmd_append(args):
    service = get_service(args.account)
    values = json.loads(args.values)

    result = service.spreadsheets().values().append(
        spreadsheetId=args.spreadsheet_id,
        range=args.range,
        valueInputOption="USER_ENTERED",
        insertDataOption="INSERT_ROWS",
        body={"values": values}
    ).execute()

    updates = result.get("updates", {})
    print(json.dumps({
        "success": True,
        "updatedRange": updates.get("updatedRange"),
        "updatedRows": updates.get("updatedRows"),
        "updatedCells": updates.get("updatedCells"),
    }, indent=2))


def cmd_clear(args):
    service = get_service(args.account)

    if not args.force:
        guard = _preflight(service, args.spreadsheet_id, args.range)
        if guard:
            print(json.dumps(guard, indent=2))
            sys.exit(1)

    result = service.spreadsheets().values().clear(
        spreadsheetId=args.spreadsheet_id,
        range=args.range
    ).execute()
    print(json.dumps({"success": True, "clearedRange": result.get("clearedRange")}, indent=2))


def cmd_create(args):
    service = get_service(args.account)
    result = service.spreadsheets().create(
        body={"properties": {"title": args.title}}
    ).execute()
    print(json.dumps({
        "success": True,
        "spreadsheetId": result.get("spreadsheetId"),
        "url": result.get("spreadsheetUrl"),
    }, indent=2))


def cmd_batch_update(args):
    requests = json.loads(args.requests)
    if not isinstance(requests, list) or not requests:
        print(json.dumps({"error": "--requests must be a non-empty JSON array of request objects"}))
        sys.exit(1)
    if not all(isinstance(r, dict) for r in requests):
        print(json.dumps({"error": "Each request must be a JSON object"}))
        sys.exit(1)

    service = get_service(args.account)
    result = service.spreadsheets().batchUpdate(
        spreadsheetId=args.spreadsheet_id,
        body={"requests": requests}
    ).execute()
    print(json.dumps({
        "success": True,
        "replies": result.get("replies", []),
    }, indent=2))


def cmd_add_sheet(args):
    service = get_service(args.account)
    result = service.spreadsheets().batchUpdate(
        spreadsheetId=args.spreadsheet_id,
        body={
            "requests": [{
                "addSheet": {"properties": {"title": args.title}}
            }]
        }
    ).execute()

    reply = result.get("replies", [{}])[0].get("addSheet", {}).get("properties", {})
    print(json.dumps({
        "success": True,
        "sheetId": reply.get("sheetId"),
        "title": reply.get("title"),
    }, indent=2))


def cmd_delete_sheet(args):
    service = get_service(args.account)
    service.spreadsheets().batchUpdate(
        spreadsheetId=args.spreadsheet_id,
        body={
            "requests": [{
                "deleteSheet": {"sheetId": args.sheet_id}
            }]
        }
    ).execute()
    print(json.dumps({"success": True}, indent=2))


def add_account_arg(p):
    p.add_argument("--account", "-a", help="Account to use")


def main():
    parser = argparse.ArgumentParser(description="Google Sheets Skill")
    subs = parser.add_subparsers(dest="command")

    subs.add_parser("accounts").set_defaults(func=cmd_accounts)

    login = subs.add_parser("login")
    login.add_argument("--account", "-a")
    login.set_defaults(func=cmd_login)

    logout = subs.add_parser("logout")
    logout.add_argument("--account", "-a")
    logout.set_defaults(func=cmd_logout)

    ls = subs.add_parser("list")
    ls.add_argument("--limit", "-l", type=int, default=20)
    add_account_arg(ls)
    ls.set_defaults(func=cmd_list)

    get = subs.add_parser("get")
    get.add_argument("spreadsheet_id")
    get.add_argument("--range", "-r")
    add_account_arg(get)
    get.set_defaults(func=cmd_get)

    read = subs.add_parser("read")
    read.add_argument("spreadsheet_id")
    read.add_argument("range")
    read.add_argument("--values-only", action="store_true",
                      help="Skip formula/spill detection (cheaper for huge reads)")
    add_account_arg(read)
    read.set_defaults(func=cmd_read)

    write = subs.add_parser("write")
    write.add_argument("spreadsheet_id")
    write.add_argument("range")
    write.add_argument("--values", "-v", required=True, help='JSON array: [["a","b"],["c","d"]]')
    write.add_argument("--force", action="store_true",
                       help="Overwrite even if target contains formulas or array-formula output")
    add_account_arg(write)
    write.set_defaults(func=cmd_write)

    append = subs.add_parser("append")
    append.add_argument("spreadsheet_id")
    append.add_argument("range")
    append.add_argument("--values", "-v", required=True)
    add_account_arg(append)
    append.set_defaults(func=cmd_append)

    clear = subs.add_parser("clear")
    clear.add_argument("spreadsheet_id")
    clear.add_argument("range")
    clear.add_argument("--force", action="store_true",
                       help="Clear even if range contains formulas or array-formula output")
    add_account_arg(clear)
    clear.set_defaults(func=cmd_clear)

    create = subs.add_parser("create")
    create.add_argument("--title", "-t", required=True)
    add_account_arg(create)
    create.set_defaults(func=cmd_create)

    batch = subs.add_parser("batch-update")
    batch.add_argument("spreadsheet_id")
    batch.add_argument("--requests", "-r", required=True,
                       help='JSON array of Sheets batchUpdate request objects')
    add_account_arg(batch)
    batch.set_defaults(func=cmd_batch_update)

    add_sheet = subs.add_parser("add-sheet")
    add_sheet.add_argument("spreadsheet_id")
    add_sheet.add_argument("--title", "-t", required=True)
    add_account_arg(add_sheet)
    add_sheet.set_defaults(func=cmd_add_sheet)

    del_sheet = subs.add_parser("delete-sheet")
    del_sheet.add_argument("spreadsheet_id")
    del_sheet.add_argument("--sheet-id", type=int, required=True)
    add_account_arg(del_sheet)
    del_sheet.set_defaults(func=cmd_delete_sheet)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)
    args.func(args)


if __name__ == "__main__":
    main()
