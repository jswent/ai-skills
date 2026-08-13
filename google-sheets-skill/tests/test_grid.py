import json
from pathlib import Path

from sheets_cli.grid import parse_range_grid

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text())


def test_semantic_values_and_overlays():
    out = parse_range_grid(load("grid_semantic.json"), "semantic")
    assert out["values"] == [
        ["Item", "Price", "Status"],
        ["Widget", "$125,000", "Approved"],
        ["Gadget", "$62,500", "Rejected"],
    ]
    assert out["rows"] == 3 and out["cols"] == 3
    assert out["formulas"] == {"B2": "=B3*2"}
    assert out["effective"] == {"B2": 125000}
    assert out["computed"] == ["A3"]
    assert out["validation"] == {
        "C2:C3": {"type": "ONE_OF_LIST",
                  "values": ["Approved", "Rejected"], "strict": True}
    }
    assert out["numberFormats"] == {"B2:B3": "$#,##0"}
    assert out["notes"] == {"A2": "Q3 restated"}
    assert out["links"] == {"C1": "https://example.com/statuses"}
    assert out["merges"] == ["A1:D1"]


def test_semantic_omits_empty_overlays():
    out = parse_range_grid({"sheets": [{"data": [{"rowData": [
        {"values": [{"formattedValue": "x",
                     "userEnteredValue": {"stringValue": "x"}}]}
    ]}]}]}, "semantic")
    assert out["values"] == [["x"]]
    for key in ("formulas", "effective", "computed", "validation",
                "numberFormats", "notes", "links", "merges"):
        assert key not in out


def test_merges_filtered_by_bounds():
    out = parse_range_grid(load("grid_semantic.json"), "semantic",
                           bounds=(5, 5, 8, 8))
    assert "merges" not in out


def test_full_formatting_and_anchors():
    out = parse_range_grid(load("grid_full.json"), "full")
    assert out["formatting"] == {"A1": {"bold": True, "bg": "#FFE699"}}
    assert out["pivotAnchors"] == ["B1"]
    assert out["protected"] == [
        {"range": "B2:B10", "description": "Finance assumptions"}
    ]


def test_semantic_ignores_full_only_fields():
    out = parse_range_grid(load("grid_full.json"), "semantic")
    assert "formatting" not in out
    assert "pivotAnchors" not in out
    assert "protected" not in out
