"""inspect command: workbook map and range inspection with detail tiers."""
import json

from .auth import CliError, get_service
from .grid import parse_range_grid
from .ranges import cell_count, grid_range_to_a1, needs_dims, parse_range

DETAIL_TIERS = ("minimal", "semantic", "full")
RANGE_CAPS = {"semantic": 20000, "full": 5000}

RANGE_FIELDS = {
    "semantic": "sheets(merges,data(startRow,startColumn,rowData(values("
                "formattedValue,userEnteredValue,effectiveValue,note,hyperlink,"
                "dataValidation,effectiveFormat.numberFormat))))",
    "full": "sheets(merges,protectedRanges,data(startRow,startColumn,rowData("
            "values(formattedValue,userEnteredValue,effectiveValue,note,"
            "hyperlink,dataValidation,effectiveFormat,pivotTable,"
            "dataSourceTable,dataSourceFormula))))",
}


def _sheet_dims(service, spreadsheet_id):
    """[(title, rows, cols)] in sheet order — the cheap metadata probe."""
    result = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        fields="sheets.properties",
    ).execute()
    dims = []
    for s in result.get("sheets", []):
        props = s.get("properties", {})
        grid = props.get("gridProperties", {})
        dims.append((props.get("title"), grid.get("rowCount", 0),
                     grid.get("columnCount", 0)))
    return dims


def _enforce_cap(service, spreadsheet_id, range_str, detail, allow_large):
    cap = RANGE_CAPS[detail]
    sheet, bounds = parse_range(range_str)
    if needs_dims(bounds):
        dims = _sheet_dims(service, spreadsheet_id)
        if sheet is None:
            match = (dims[0][1], dims[0][2]) if dims else (0, 0)
        else:
            match = next(((r, c) for t, r, c in dims if t == sheet), None)
            if match is None:
                raise CliError({"error": f"Unknown sheet: {sheet}"})
        cells = cell_count(bounds, sheet_rows=match[0], sheet_cols=match[1])
    else:
        cells = cell_count(bounds)
    if cells > cap and not allow_large:
        raise CliError({
            "error": f"Range too large for --detail {detail}",
            "cells": cells,
            "cap": cap,
            "hints": ["narrow the range", "use --detail minimal",
                      "re-run with --allow-large"],
        })


def range_inspect(service, spreadsheet_id, range_str, detail, allow_large=False):
    if detail == "minimal":
        result = service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id, range=range_str).execute()
        values = result.get("values", [])
        return {
            "range": result.get("range", range_str),
            "detail": "minimal",
            "values": values,
            "rows": len(values),
            "cols": max((len(r) for r in values), default=0),
        }
    _enforce_cap(service, spreadsheet_id, range_str, detail, allow_large)
    result = service.spreadsheets().get(
        spreadsheetId=spreadsheet_id,
        ranges=[range_str],
        includeGridData=True,
        fields=RANGE_FIELDS[detail],
    ).execute()
    _, bounds = parse_range(range_str)
    out = {"range": range_str, "detail": detail}
    out.update(parse_range_grid(result, detail, bounds))
    return out


def cmd_inspect(args):
    service = get_service(args.account)
    if args.range:
        out = range_inspect(service, args.spreadsheet_id, args.range,
                            args.detail, args.allow_large)
    else:
        out = workbook_map(service, args.spreadsheet_id, args.detail)
    print(json.dumps(out, indent=2))
