from pathlib import Path


def test_skill_dir_resolves_to_skill_root():
    from sheets_cli.bootstrap import SKILL_DIR
    assert (SKILL_DIR / "SKILL.md").exists()
    assert SKILL_DIR.name == "google-sheets-skill"


def test_cli_error_payload():
    from sheets_cli.auth import CliError
    err = CliError({"error": "boom", "hints": ["x"]})
    assert err.payload == {"error": "boom", "hints": ["x"]}


def test_api_error_payload_maps_status():
    from sheets_cli.auth import api_error_payload

    class FakeResp:
        status = 404

    class FakeHttpError(Exception):
        resp = FakeResp()
        content = b'{"error": {"message": "Requested entity was not found."}}'

    payload = api_error_payload(FakeHttpError())
    assert payload["error"] == "Spreadsheet not found"
    assert payload["detail"] == "Requested entity was not found."
