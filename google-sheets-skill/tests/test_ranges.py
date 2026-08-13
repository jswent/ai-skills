import pytest

from sheets_cli.ranges import (
    a1, cell_count, coalesce_rects, coalesce_runs, col_index, col_letter,
    expand_write_range, grid_range_to_a1, needs_dims, parse_bounds,
    parse_range, quote_sheet, range_ref, split_range,
)


def test_col_letter_roundtrip():
    assert col_letter(0) == "A"
    assert col_letter(27) == "AB"
    assert col_index("AB") == 27
    assert a1(1, 3) == "B4"


def test_split_range():
    assert split_range("Sheet1!A1:B2") == ("Sheet1", "A1:B2")
    assert split_range("'My Tab'!A1") == ("My Tab", "A1")
    assert split_range("A1:B2") == (None, "A1:B2")


def test_parse_bounds():
    assert parse_bounds("A1:C5") == (0, 0, 2, 4)
    assert parse_bounds("B4") == (1, 3, 1, 3)
    assert parse_bounds("A:C") == (0, None, 2, None)
    assert parse_bounds("B5:D") == (1, 4, 3, None)
    with pytest.raises(ValueError):
        parse_bounds("NotARange!!")


def test_parse_range():
    assert parse_range("Sheet1!A1:B2") == ("Sheet1", (0, 0, 1, 1))
    assert parse_range("A1:B2") == (None, (0, 0, 1, 1))
    assert parse_range("Sheet1") == ("Sheet1", None)
    assert parse_range("'My Tab'") == ("My Tab", None)


def test_needs_dims():
    assert needs_dims(None) is True
    assert needs_dims((0, None, 2, None)) is True
    assert needs_dims((0, 0, 1, 1)) is False


def test_cell_count():
    assert cell_count((0, 0, 2, 4)) == 15
    assert cell_count((0, None, 2, None), sheet_rows=100, sheet_cols=26) == 300
    assert cell_count(None, sheet_rows=100, sheet_cols=26) == 2600
    with pytest.raises(ValueError):
        cell_count((0, None, 2, None))


def test_quote_sheet():
    assert quote_sheet("Sheet1") == "Sheet1"
    assert quote_sheet("My Tab") == "'My Tab'"


def test_grid_range_to_a1():
    gr = {"startRowIndex": 0, "endRowIndex": 1,
          "startColumnIndex": 0, "endColumnIndex": 4}
    assert grid_range_to_a1(gr) == "A1:D1"
    assert grid_range_to_a1(gr, "My Tab") == "'My Tab'!A1:D1"
    single = {"startRowIndex": 3, "endRowIndex": 4,
              "startColumnIndex": 1, "endColumnIndex": 2}
    assert grid_range_to_a1(single) == "B4"


def test_grid_range_to_a1_open_sides_stay_ranges():
    # Whole row/column: ends read alike but must not collapse to "1" / "A",
    # which are not valid A1 ranges.
    assert grid_range_to_a1({"startRowIndex": 0, "endRowIndex": 1}) == "1:1"
    assert grid_range_to_a1(
        {"startColumnIndex": 0, "endColumnIndex": 1}) == "A:A"
    assert grid_range_to_a1(
        {"startColumnIndex": 0, "endColumnIndex": 19}) == "A:S"


def test_coalesce_runs():
    assert coalesce_runs({(1, 1), (2, 1), (3, 1), (5, 1)}) == ["B2:B4", "B6"]


def test_coalesce_rects_merges_blocks():
    cells = {}
    for r in range(1, 4):          # rows 2-4
        for c in range(2, 4):      # cols C-D
            cells[(r, c)] = "$#,##0"
    cells[(6, 2)] = "0.0%"
    assert coalesce_rects(cells) == {"C2:D4": "$#,##0", "C7": "0.0%"}


def test_coalesce_rects_distinct_values_not_merged():
    cells = {(0, 0): "a", (0, 1): "b"}
    assert coalesce_rects(cells) == {"A1": "a", "B1": "b"}


def test_expand_write_range():
    assert expand_write_range("Sheet1!B2", 2, 3) == "Sheet1!B2:D3"
    assert expand_write_range("B2:Z99", 1, 1) == "B2:B2"
    assert expand_write_range("Sheet1", 2, 2) == "Sheet1!A1:B2"
