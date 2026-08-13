"""Parse spreadsheets.get(includeGridData) responses into values + overlays."""
from .ranges import a1, coalesce_rects, coalesce_runs, grid_range_to_a1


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
