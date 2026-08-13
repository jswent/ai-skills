"""Value commands: write/append/clear with formula preflight, read alias."""
import json
import sys

from .auth import get_service
from .grid import parse_range_grid
from .inspect_cmd import range_inspect
from .ranges import expand_write_range

# Field mask keeps includeGridData responses small: per-cell display value and
# entered value only, no formatting metadata.
GRID_FIELDS = "sheets(data(startRow,startColumn,rowData(values(formattedValue,userEnteredValue))))"

GUARD_HINT = (
    "These cells are produced by a formula; overwriting them breaks it "
    "(writing into array-formula output causes #REF! in the anchor cell). "
    "Re-run with --force to overwrite anyway."
)


def _preflight(service, spreadsheet_id, target_range):
    """Return an error dict if the target range contains formulas or
    array-formula output, else None."""
    result = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        ranges=[target_range],
        includeGridData=True,
        fields=GRID_FIELDS,
    ).execute()
    parsed = parse_range_grid(result, "semantic")
    if not parsed.get("formulas") and not parsed.get("computed"):
        return None
    return {
        "error": "Target range contains formulas or array-formula output",
        "formulas": parsed.get("formulas", {}),
        "computed": parsed.get("computed", []),
        "hint": GUARD_HINT,
    }


def cmd_read(args):
    """Deprecated alias for inspect."""
    service = get_service(args.account)
    detail = "minimal" if args.values_only else "semantic"
    out = range_inspect(service, args.spreadsheet_id, args.range, detail)
    out["deprecated"] = "use inspect"
    print(json.dumps(out, indent=2))


def cmd_write(args):
    service = get_service(args.account)
    values = json.loads(args.values)

    if not args.force and values:
        ncols = max((len(r) for r in values), default=0)
        if ncols:
            target = expand_write_range(args.range, len(values), ncols)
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
