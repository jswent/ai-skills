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


WORKBOOK_FIELDS = {
    "minimal": "spreadsheetId,spreadsheetUrl,properties.title,sheets.properties",
    "semantic": "spreadsheetId,spreadsheetUrl,properties.title,namedRanges,"
                "sheets(properties,merges,protectedRanges,tables,"
                "charts(chartId),conditionalFormats(ranges),"
                "filterViews(filterViewId),bandedRanges(bandedRangeId),"
                "slicers(slicerId))",
    "full": "spreadsheetId,spreadsheetUrl,properties.title,namedRanges,"
            "sheets(properties,merges,protectedRanges,tables,charts,"
            "conditionalFormats,filterViews,bandedRanges,slicers)",
}

_COUNTED = ("charts", "conditionalFormats", "filterViews", "bandedRanges",
            "slicers")


def workbook_map(service, spreadsheet_id, detail, ranges=None):
    kwargs = {"spreadsheetId": spreadsheet_id,
              "fields": WORKBOOK_FIELDS[detail]}
    if ranges:
        kwargs["ranges"] = ranges
    result = service.spreadsheets().get(**kwargs).execute()

    titles = {s["properties"]["sheetId"]: s["properties"]["title"]
              for s in result.get("sheets", [])}

    sheets = []
    for s in result.get("sheets", []):
        props = s.get("properties", {})
        grid = props.get("gridProperties", {})
        entry = {
            "sheetId": props.get("sheetId"),
            "title": props.get("title"),
            "index": props.get("index"),
            "rows": grid.get("rowCount", 0),
            "cols": grid.get("columnCount", 0),
        }
        if detail != "minimal":
            if grid.get("frozenRowCount"):
                entry["frozenRows"] = grid["frozenRowCount"]
            if grid.get("frozenColumnCount"):
                entry["frozenCols"] = grid["frozenColumnCount"]
            if props.get("hidden"):
                entry["hidden"] = True
            merges = [grid_range_to_a1(m) for m in s.get("merges", [])]
            if merges:
                entry["merges"] = merges
            for key in _COUNTED:
                if not s.get(key):
                    continue
                entry[key] = len(s[key]) if detail == "semantic" else s[key]
        sheets.append(entry)

    out = {
        "spreadsheetId": result.get("spreadsheetId"),
        "title": result.get("properties", {}).get("title"),
        "url": result.get("spreadsheetUrl"),
        "detail": detail,
        "sheets": sheets,
    }
    if detail == "minimal":
        return out

    named = []
    for nr in result.get("namedRanges", []):
        gr = nr.get("range", {})
        named.append({"name": nr.get("name"),
                      "range": grid_range_to_a1(gr, titles.get(gr.get("sheetId")))})
    if named:
        out["namedRanges"] = named

    tables = []
    protected = []
    for s in result.get("sheets", []):
        title = s.get("properties", {}).get("title")
        for t in s.get("tables", []):
            tables.append({"name": t.get("name"), "tableId": t.get("tableId"),
                           "range": grid_range_to_a1(t.get("range", {}), title)})
        for pr in s.get("protectedRanges", []):
            gr = pr.get("range")
            entry = {"range": grid_range_to_a1(gr, title) if gr else None}
            if pr.get("description"):
                entry["description"] = pr["description"]
            if pr.get("warningOnly"):
                entry["warningOnly"] = True
            protected.append(entry)
    if tables:
        out["tables"] = tables
    if protected:
        out["protectedRanges"] = protected
    return out


def cmd_inspect(args):
    service = get_service(args.account)
    if args.range:
        out = range_inspect(service, args.spreadsheet_id, args.range,
                            args.detail, args.allow_large)
    else:
        out = workbook_map(service, args.spreadsheet_id, args.detail)
    print(json.dumps(out, indent=2))
