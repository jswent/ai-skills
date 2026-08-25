#!/usr/bin/env python3
# GENERATED FILE - do not edit. Edit src/sheets_cli/ and run build.py.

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

import json
import os
import sys
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import re
import argparse
from googleapiclient.errors import HttpError


# --- auth ---

"""OAuth credentials, token store, service construction, API error mapping."""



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


# --- ranges ---

"""A1 range math: parsing, sizing, coalescing. Pure functions, no API imports."""


def col_letter(index):
    letters = ""
    while index >= 0:
        letters = chr(index % 26 + ord("A")) + letters
        index = index // 26 - 1
    return letters


def col_index(letters):
    index = 0
    for c in letters.upper():
        index = index * 26 + (ord(c) - ord("A") + 1)
    return index - 1


def a1(col, row):
    return f"{col_letter(col)}{row + 1}"


_SHEET_RE = re.compile(r"^(?:'([^']*)'|([^'!]+))!(.*)$")
_CELL_RE = re.compile(r"^\$?([A-Za-z]{1,3})?\$?([0-9]+)?$")


def split_range(range_str):
    """'Sheet!A1:B2' -> ('Sheet', 'A1:B2'); no '!' -> (None, range_str)."""
    m = _SHEET_RE.match(range_str)
    if m:
        sheet = m.group(1) if m.group(1) is not None else m.group(2)
        return sheet, m.group(3)
    return None, range_str


def parse_bounds(cellpart):
    """'A1:C5' -> (0, 0, 2, 4), 0-based inclusive; None marks an unbounded
    side ('A:C' -> (0, None, 2, None)). Raises ValueError on non-cell input."""
    parts = cellpart.split(":")
    if len(parts) > 2:
        raise ValueError(f"Invalid range: {cellpart}")
    refs = []
    for part in parts:
        m = _CELL_RE.match(part)
        if not m or (not m.group(1) and not m.group(2)):
            raise ValueError(f"Invalid range: {cellpart}")
        col = col_index(m.group(1)) if m.group(1) else None
        row = int(m.group(2)) - 1 if m.group(2) else None
        refs.append((col, row))
    if len(refs) == 1:
        col, row = refs[0]
        if col is None or row is None:
            raise ValueError(f"Invalid range: {cellpart}")
        return (col, row, col, row)
    (c0, r0), (c1, r1) = refs
    return (c0, r0, c1, r1)


def parse_range(range_str):
    """Full A1 range -> (sheet_title_or_None, bounds_or_None).

    bounds None means a whole tab (bare sheet name)."""
    sheet, rest = split_range(range_str)
    if sheet is not None:
        if not rest:
            return sheet, None
        return sheet, parse_bounds(rest)
    try:
        return None, parse_bounds(rest)
    except ValueError:
        name = range_str
        if len(name) >= 2 and name.startswith("'") and name.endswith("'"):
            name = name[1:-1]
        return name, None


def needs_dims(bounds):
    return bounds is None or any(b is None for b in bounds)


def cell_count(bounds, sheet_rows=None, sheet_cols=None):
    """Cells in bounds; unbounded sides resolve against sheet dimensions."""
    if bounds is None:
        bounds = (None, None, None, None)
    c0, r0, c1, r1 = bounds
    if (c0 is None or c1 is None) and sheet_cols is None:
        raise ValueError("column-unbounded range needs sheet dimensions")
    if (r0 is None or r1 is None) and sheet_rows is None:
        raise ValueError("row-unbounded range needs sheet dimensions")
    c0 = 0 if c0 is None else c0
    r0 = 0 if r0 is None else r0
    c1 = sheet_cols - 1 if c1 is None else c1
    r1 = sheet_rows - 1 if r1 is None else r1
    return (abs(c1 - c0) + 1) * (abs(r1 - r0) + 1)


def range_ref(c0, r0, c1, r1):
    start = a1(c0, r0)
    return start if (c0, r0) == (c1, r1) else f"{start}:{a1(c1, r1)}"


def quote_sheet(title):
    if re.fullmatch(r"[A-Za-z0-9_]+", title):
        return title
    return "'" + title.replace("'", "''") + "'"


def grid_range_to_a1(gr, sheet_title=None):
    """Sheets API GridRange (end-exclusive) -> A1 string; open sides allowed."""
    c0, r0 = gr.get("startColumnIndex"), gr.get("startRowIndex")
    c1, r1 = gr.get("endColumnIndex"), gr.get("endRowIndex")
    start = (col_letter(c0) if c0 is not None else "")
    start += str(r0 + 1) if r0 is not None else ""
    end = (col_letter(c1 - 1) if c1 is not None else "")
    end += str(r1) if r1 is not None else ""
    # Only a fully-bounded range collapses to a single ref: an open-sided one
    # whose ends read alike is a whole row/column ("1:1", "A:A"), and dropping
    # half of it would leave a string that is not valid A1 notation.
    bounded = None not in (c0, r0, c1, r1)
    ref = start if (bounded and start == end) else f"{start}:{end}"
    if sheet_title is not None:
        return f"{quote_sheet(sheet_title)}!{ref}"
    return ref


def coalesce_runs(cells):
    """Merge (row, col) 0-based cells into per-column vertical runs: "B2", "B2:B4"."""
    by_col = {}
    for row, col in cells:
        by_col.setdefault(col, []).append(row)

    def run_ref(col, start, end):
        ref = f"{col_letter(col)}{start + 1}"
        return ref if end == start else f"{ref}:{col_letter(col)}{end + 1}"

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


def _rects(cells):
    """Set of (row, col) -> list of (c0, r0, c1, r1) rectangles via greedy
    row-run merge: identical horizontal runs in consecutive rows fuse."""
    by_row = {}
    for r, c in cells:
        by_row.setdefault(r, set()).add(c)
    runs_by_row = {}
    for r, cols in by_row.items():
        runs = []
        ordered = sorted(cols)
        start = prev = ordered[0]
        for c in ordered[1:]:
            if c == prev + 1:
                prev = c
                continue
            runs.append((start, prev))
            start = prev = c
        runs.append((start, prev))
        runs_by_row[r] = runs

    rects = []
    open_runs = {}  # (c0, c1) -> start_row
    prev_row = None
    for r in sorted(runs_by_row):
        if prev_row is not None and r != prev_row + 1:
            for (c0, c1), start_row in open_runs.items():
                rects.append((c0, start_row, c1, prev_row))
            open_runs = {}
        current = set(runs_by_row[r])
        for (c0, c1), start_row in list(open_runs.items()):
            if (c0, c1) not in current:
                rects.append((c0, start_row, c1, prev_row))
                del open_runs[(c0, c1)]
        for c0, c1 in current:
            open_runs.setdefault((c0, c1), r)
        prev_row = r
    for (c0, c1), start_row in open_runs.items():
        rects.append((c0, start_row, c1, prev_row))
    return sorted(rects, key=lambda t: (t[1], t[0]))


def coalesce_rects(cell_values):
    """{(row, col): value} -> {a1_range: value}, equal values merged into
    rectangles. Values must be JSON-serializable (used as the group key)."""
    groups = {}
    for cell, value in cell_values.items():
        key = json.dumps(value, sort_keys=True)
        groups.setdefault(key, (value, set()))[1].add(cell)
    out = {}
    for _, (value, cells) in sorted(groups.items()):
        for c0, r0, c1, r1 in _rects(cells):
            out[range_ref(c0, r0, c1, r1)] = value
    return out


def expand_write_range(range_str, nrows, ncols):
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
    c0 = col_index(m.group(1)) if valid and m.group(1) else 0
    r0 = int(m.group(2)) - 1 if valid and m.group(2) else 0
    prefix = f"{sheet}!" if sheet else ""
    return f"{prefix}{col_letter(c0)}{r0 + 1}:{col_letter(c0 + ncols - 1)}{r0 + nrows}"


# --- grid ---

"""Parse spreadsheets.get(includeGridData) responses into values + overlays."""


def _scalar(effective_value):
    if not effective_value:
        return None
    for key in ("numberValue", "stringValue", "boolValue"):
        if key in effective_value:
            return effective_value[key]
    return None  # errorValue: the display string already shows the error


def _validation_summary(dv):
    cond = dv.get("condition", {})
    out = {"type": cond.get("type")}
    values = [v["userEnteredValue"] for v in cond.get("values", [])
              if "userEnteredValue" in v]
    if values:
        out["values"] = values
    if "strict" in dv:
        out["strict"] = dv["strict"]
    if dv.get("showCustomUi"):
        out["showCustomUi"] = True
    return out


def _hex_color(color):
    if color is None:
        return None
    channels = [int(round(color.get(k, 0) * 255))
                for k in ("red", "green", "blue")]
    return "#%02X%02X%02X" % tuple(channels)


def _format_summary(ef):
    out = {}
    tf = ef.get("textFormat", {})
    if tf.get("bold"):
        out["bold"] = True
    if tf.get("italic"):
        out["italic"] = True
    if tf.get("fontSize") not in (None, 10):
        out["fontSize"] = tf["fontSize"]
    fg = _hex_color(tf.get("foregroundColor"))
    if fg and fg != "#000000":
        out["fg"] = fg
    bg = _hex_color(ef.get("backgroundColor"))
    if bg and bg != "#FFFFFF":
        out["bg"] = bg
    if ef.get("horizontalAlignment"):
        out["align"] = ef["horizontalAlignment"].lower()
    borders = ef.get("borders")
    if borders:
        sides = sorted(s for s in ("top", "bottom", "left", "right")
                       if borders.get(s, {}).get("style") not in (None, "NONE"))
        if sides:
            out["borders"] = sides
    return out


def _overlaps(gr, bounds):
    """GridRange (end-exclusive) vs parsed bounds (inclusive, None=open)."""
    if bounds is None or any(b is None for b in bounds):
        return True
    c0, r0, c1, r1 = bounds
    if gr.get("endColumnIndex") is not None and gr["endColumnIndex"] <= c0:
        return False
    if gr.get("endRowIndex") is not None and gr["endRowIndex"] <= r0:
        return False
    if gr.get("startColumnIndex", 0) > c1:
        return False
    if gr.get("startRowIndex", 0) > r1:
        return False
    return True


def parse_range_grid(result, detail, bounds=None):
    """First sheet, first data block of a grid response -> output dict.

    Overlay keys appear only when non-empty. bounds (from parse_range) filters
    sheet-level merges/protected ranges to those intersecting the request.
    """
    sheets = result.get("sheets") or []
    sheet = sheets[0] if sheets else {}
    blocks = sheet.get("data") or []
    block = blocks[0] if blocks else {}
    row0 = block.get("startRow", 0)
    col0 = block.get("startColumn", 0)

    values = []
    formulas = {}
    effective = {}
    spills = set()
    notes = {}
    links = {}
    validation_cells = {}
    number_format_cells = {}
    formatting_cells = {}
    pivot_anchors = []
    data_source_anchors = []

    for r, row in enumerate(block.get("rowData") or []):
        cells = row.get("values") or []
        keep = len(cells)
        while keep and "formattedValue" not in cells[keep - 1] \
                and "userEnteredValue" not in cells[keep - 1] \
                and "pivotTable" not in cells[keep - 1]:
            keep -= 1
        out_row = []
        for c in range(keep):
            cell = cells[c]
            addr = a1(col0 + c, row0 + r)
            out_row.append(cell.get("formattedValue", ""))
            entered = cell.get("userEnteredValue")
            if entered and "formulaValue" in entered:
                formulas[addr] = entered["formulaValue"]
                value = _scalar(cell.get("effectiveValue"))
                if value is not None:
                    effective[addr] = value
            elif entered is None and "formattedValue" in cell:
                spills.add((row0 + r, col0 + c))
            if "note" in cell:
                notes[addr] = cell["note"]
            if "hyperlink" in cell:
                links[addr] = cell["hyperlink"]
            if "dataValidation" in cell:
                validation_cells[(row0 + r, col0 + c)] = \
                    _validation_summary(cell["dataValidation"])
            nf = cell.get("effectiveFormat", {}).get("numberFormat")
            if nf:
                number_format_cells[(row0 + r, col0 + c)] = \
                    nf.get("pattern") or nf.get("type")
            if detail == "full":
                if "pivotTable" in cell:
                    pivot_anchors.append(addr)
                if "dataSourceTable" in cell or "dataSourceFormula" in cell:
                    data_source_anchors.append(addr)
                summary = _format_summary(cell.get("effectiveFormat", {}))
                if summary:
                    formatting_cells[(row0 + r, col0 + c)] = summary
        values.append(out_row)
    while values and not values[-1]:
        values.pop()

    out = {
        "values": values,
        "rows": len(values),
        "cols": max((len(r) for r in values), default=0),
    }
    if formulas:
        out["formulas"] = formulas
    if effective:
        out["effective"] = effective
    if spills:
        out["computed"] = coalesce_runs(spills)
    if validation_cells:
        out["validation"] = coalesce_rects(validation_cells)
    if number_format_cells:
        out["numberFormats"] = coalesce_rects(number_format_cells)
    if notes:
        out["notes"] = notes
    if links:
        out["links"] = links
    merges = [grid_range_to_a1(m) for m in sheet.get("merges") or []
              if _overlaps(m, bounds)]
    if merges:
        out["merges"] = merges
    if detail == "full":
        if formatting_cells:
            out["formatting"] = coalesce_rects(formatting_cells)
        if pivot_anchors:
            out["pivotAnchors"] = pivot_anchors
        if data_source_anchors:
            out["dataSourceRanges"] = data_source_anchors
        protected = []
        for pr in sheet.get("protectedRanges") or []:
            gr = pr.get("range")
            if not gr or not _overlaps(gr, bounds):
                continue
            entry = {"range": grid_range_to_a1(gr)}
            if pr.get("description"):
                entry["description"] = pr["description"]
            if pr.get("warningOnly"):
                entry["warningOnly"] = True
            protected.append(entry)
        if protected:
            out["protected"] = protected
    return out


# --- inspect_cmd ---

"""inspect command: workbook map and range inspection with detail tiers."""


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


# --- values_cmds ---

"""Value commands: write/append/clear with formula preflight, read alias."""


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


# --- admin_cmds ---

"""Admin commands: auth, listing, spreadsheet/tab management, raw batchUpdate."""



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


# --- cli ---

"""Argparse wiring and dispatch."""




def add_account_arg(p):
    p.add_argument("--account", "-a", help="Account to use")


def build_parser():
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

    ins = subs.add_parser(
        "inspect", help="Workbook map (no range) or range inspection")
    ins.add_argument("spreadsheet_id")
    ins.add_argument("range", nargs="?")
    ins.add_argument("--detail", "-d", choices=DETAIL_TIERS,
                     default="semantic",
                     help="minimal: values only; semantic: + formulas, "
                          "validation, formats; full: + formatting, pivots, "
                          "protection")
    ins.add_argument("--allow-large", action="store_true",
                     help="Bypass the per-tier cell-count cap")
    add_account_arg(ins)
    ins.set_defaults(func=cmd_inspect)

    get = subs.add_parser("get", help="Deprecated alias for inspect")
    get.add_argument("spreadsheet_id")
    get.add_argument("--range", "-r")
    add_account_arg(get)
    get.set_defaults(func=cmd_get)

    read = subs.add_parser("read", help="Deprecated alias for inspect")
    read.add_argument("spreadsheet_id")
    read.add_argument("range")
    read.add_argument("--values-only", action="store_true",
                      help="Skip formula/spill detection (cheaper for huge reads)")
    add_account_arg(read)
    read.set_defaults(func=cmd_read)

    write = subs.add_parser("write")
    write.add_argument("spreadsheet_id")
    write.add_argument("range")
    write.add_argument("--values", "-v", required=True,
                       help='JSON array: [["a","b"],["c","d"]]')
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

    return parser


def dispatch(args):
    try:
        args.func(args)
    except CliError as e:
        print(json.dumps(e.payload, indent=2))
        sys.exit(1)
    except HttpError as e:
        print(json.dumps(api_error_payload(e), indent=2))
        sys.exit(1)


def main():
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)
    dispatch(args)


if __name__ == "__main__":
    main()
