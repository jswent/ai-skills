import json

import pytest

from sheets_cli.cli import build_parser, dispatch
from sheets_cli.auth import CliError


def test_parser_has_all_commands():
    parser = build_parser()
    sub = next(a for a in parser._actions
               if a.__class__.__name__ == "_SubParsersAction")
    commands = set(sub.choices)
    assert {"inspect", "get", "read", "write", "append", "clear", "create",
            "batch-update", "add-sheet", "delete-sheet", "list", "accounts",
            "login", "logout"} <= commands


def test_inspect_args_defaults():
    parser = build_parser()
    args = parser.parse_args(["inspect", "SID"])
    assert args.range is None
    assert args.detail == "semantic"
    assert args.allow_large is False
    args = parser.parse_args(["inspect", "SID", "Sheet1!A1:B2",
                              "--detail", "full", "--allow-large"])
    assert args.range == "Sheet1!A1:B2"
    assert args.detail == "full"
    assert args.allow_large is True


def test_dispatch_prints_cli_error_and_exits_1(capsys):
    def boom(args):
        raise CliError({"error": "nope", "hints": ["h"]})

    class Args:
        func = staticmethod(boom)

    with pytest.raises(SystemExit) as exc:
        dispatch(Args())
    assert exc.value.code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"error": "nope", "hints": ["h"]}
