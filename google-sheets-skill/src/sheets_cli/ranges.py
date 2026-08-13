"""A1 range math: parsing, sizing, coalescing. Pure functions, no API imports."""
import json
import re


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
