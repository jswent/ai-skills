"""Admin commands: auth, listing, spreadsheet/tab management, raw batchUpdate."""
import json
import sys

from .auth import TOKENS_DIR, get_credentials, get_drive_service, get_service, get_token_path
from .inspect_cmd import workbook_map


def cmd_accounts(args):
    accounts = []
    for f in TOKENS_DIR.glob("token_*.json"):
        accounts.append({"name": f.stem.replace("token_", ""), "file": str(f)})
    print(json.dumps({"accounts": accounts}, indent=2))


def cmd_login(args):
    get_credentials(args.account)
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
    """Deprecated alias for inspect (workbook, minimal)."""
    service = get_service(args.account)
    out = workbook_map(service, args.spreadsheet_id, "minimal",
                       ranges=[args.range] if args.range else None)
    out["deprecated"] = "use inspect"
    print(json.dumps(out, indent=2))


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
