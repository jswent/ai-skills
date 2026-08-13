import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from sheets_cli.auth import CliError
from sheets_cli.inspect_cmd import RANGE_CAPS, range_inspect

FIXTURES = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIXTURES / name).read_text())


def make_service(get_response=None, values_response=None, dims_response=None):
    """Fake Sheets service. spreadsheets().get() returns dims_response when
    called with fields='sheets.properties' (the dims probe), else get_response."""
    service = MagicMock()
    # Seeded so tests can assert no grid call happened: on a bare MagicMock,
    # hasattr() is always True because attributes are auto-created.
    service.last_get_kwargs = None

    def get_side_effect(**kwargs):
        call = MagicMock()
        if kwargs.get("fields") == "sheets.properties":
            call.execute.return_value = dims_response or {}
        else:
            call.execute.return_value = get_response or {}
            service.last_get_kwargs = kwargs
        return call

    service.spreadsheets.return_value.get.side_effect = get_side_effect
    service.spreadsheets.return_value.values.return_value.get \
        .return_value.execute.return_value = values_response or {}
    return service


def test_minimal_uses_values_get():
    service = make_service(values_response={
        "range": "Sheet1!A1:B2", "values": [["a", "b"], ["c", "d"]]})
    out = range_inspect(service, "SID", "Sheet1!A1:B2", "minimal")
    assert out == {"range": "Sheet1!A1:B2", "detail": "minimal",
                   "values": [["a", "b"], ["c", "d"]], "rows": 2, "cols": 2}


def test_semantic_requests_semantic_mask():
    service = make_service(get_response=load("grid_semantic.json"))
    out = range_inspect(service, "SID", "Sheet1!A1:C3", "semantic")
    assert out["detail"] == "semantic"
    assert out["formulas"] == {"B2": "=B3*2"}
    fields = service.last_get_kwargs["fields"]
    assert "dataValidation" in fields
    assert "effectiveFormat.numberFormat" in fields
    assert "pivotTable" not in fields
    assert service.last_get_kwargs["includeGridData"] is True
    assert service.last_get_kwargs["ranges"] == ["Sheet1!A1:C3"]


def test_full_requests_full_mask():
    service = make_service(get_response=load("grid_full.json"))
    out = range_inspect(service, "SID", "Sheet1!A1:B1", "full")
    fields = service.last_get_kwargs["fields"]
    assert "pivotTable" in fields
    assert "protectedRanges" in fields
    assert out["pivotAnchors"] == ["B1"]


def test_bounded_range_over_cap_errors_without_api_grid_call():
    service = make_service()
    with pytest.raises(CliError) as exc:
        range_inspect(service, "SID", "Sheet1!A1:Z40000", "semantic")
    payload = exc.value.payload
    assert payload["cap"] == RANGE_CAPS["semantic"]
    assert payload["cells"] == 26 * 40000
    assert "re-run with --allow-large" in payload["hints"][2]
    assert service.last_get_kwargs is None


def test_unbounded_range_resolves_dims():
    dims = {"sheets": [{"properties": {
        "sheetId": 0, "title": "Sheet1",
        "gridProperties": {"rowCount": 50000, "columnCount": 26}}}]}
    service = make_service(dims_response=dims)
    with pytest.raises(CliError) as exc:
        range_inspect(service, "SID", "Sheet1", "semantic")
    assert exc.value.payload["cells"] == 50000 * 26


def test_allow_large_bypasses_cap():
    service = make_service(get_response=load("grid_semantic.json"))
    out = range_inspect(service, "SID", "Sheet1!A1:Z40000", "semantic",
                        allow_large=True)
    assert out["detail"] == "semantic"


def test_unknown_sheet_errors():
    dims = {"sheets": [{"properties": {
        "sheetId": 0, "title": "Sheet1",
        "gridProperties": {"rowCount": 100, "columnCount": 26}}}]}
    service = make_service(dims_response=dims)
    with pytest.raises(CliError) as exc:
        range_inspect(service, "SID", "Nope!A:B", "semantic")
    assert "Unknown sheet" in exc.value.payload["error"]
