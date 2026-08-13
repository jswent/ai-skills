"""Argparse wiring and dispatch."""
import argparse
import json
import sys

from googleapiclient.errors import HttpError

from .admin_cmds import cmd_accounts, cmd_add_sheet, cmd_batch_update, cmd_create, cmd_delete_sheet, cmd_get, cmd_list, cmd_login, cmd_logout
from .auth import CliError, api_error_payload
from .inspect_cmd import DETAIL_TIERS, cmd_inspect
from .values_cmds import cmd_append, cmd_clear, cmd_read, cmd_write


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
