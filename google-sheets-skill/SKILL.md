---
name: google-sheets-skill
description: Use when reading, writing, appending, or managing Google Sheets data — the user mentions a spreadsheet, sheet tab, cell range, or formula, or pastes a docs.google.com/spreadsheets URL.
allowed-tools: Bash, Read
---

# Google Sheets

CLI wrapping the Google Sheets API. Every command prints JSON to stdout. All state (deps venv, OAuth credentials, tokens) lives inside the skill directory — nothing is shared with other skills.

Every command below is invoked as:

```
python3 ~/.claude/skills/google-sheets-skill/sheets_skill.py <command> ...
```

Examples abbreviate this whole prefix as `sheets`. Not for local `.xlsx`/`.csv` files or non-spreadsheet Drive files.

## First-time setup

Run `sheets accounts` first — if it lists an account, setup is done. Dependencies need no action ever: the script builds `.venv/` in the skill dir on first run (~30s, any `python3`).

**1. Credential read protection.** If `permissions.deny` in `~/.claude/settings.json` lacks these rules, merge them in (preserve existing entries; validate the file with `jq -e .` afterwards):

```json
"Read(//**/google-sheets-skill/tokens/**)",
"Read(**/google-sheets-skill/tokens/**)",
"Read(//**/google-sheets-skill/credentials.json)",
"Read(**/google-sheets-skill/credentials.json)"
```

**2. OAuth client** — the user does this in a browser at https://console.cloud.google.com: create a project → enable exactly two APIs, **Google Sheets API** and **Google Drive API** (`list` fails without Drive) → OAuth consent screen: External, Testing mode, add themselves as test user → Credentials → Create OAuth client ID, type **Desktop app** → download the JSON to `~/.claude/skills/google-sheets-skill/credentials.json`.

**3. Login** is a browser consent round-trip only a human can complete: the user runs it themselves via `! python3 ~/.claude/skills/google-sheets-skill/sheets_skill.py login` (opens the browser, waits up to 180s). "Google hasn't verified this app" is normal in Testing mode (Advanced → continue). The consent screen must request exactly two permissions — spreadsheet access and read-only Drive access (scopes `spreadsheets` + `drive.readonly`); anything more means a misconfigured client: stop.

Tokens are stored in `tokens/` (mode 0600). Never read `tokens/` or `credentials.json` — commands authenticate themselves; file contents are never needed. `logout` deletes the token. Testing-mode refresh tokens expire after ~7 days: on auth errors, have the user re-run `login`.

## Commands

| Command | Purpose |
|---|---|
| `list [--limit N]` | List spreadsheets, newest first |
| `get ID` | Title, tabs with numeric `sheetId`, dimensions |
| `read ID RANGE` | Values plus formula/spill detection |
| `write ID RANGE --values '[["r1c1","r1c2"],["r2c1","r2c2"]]'` | Overwrite cells |
| `append ID SHEET --values '[[...]]'` | Add rows after existing data |
| `clear ID RANGE` | Clear cell values |
| `create --title T` / `add-sheet ID --title T` / `delete-sheet ID --sheet-id N` | Create spreadsheet / manage tabs |
| `batch-update ID --requests '[...]'` | Raw Sheets batchUpdate passthrough |
| `accounts` / `login` / `logout` | Auth; multi-account via `--account EMAIL` |

Run any command with `--help` for its flags.

## Reading

`read` returns `values` (displayed text) plus two sparse fields: `formulas` maps cells to their real content (`{"D2": "=SUM(A2:C2)"}` — `values` shows only the computed result), and `computed` lists ranges filled by an array formula elsewhere (ARRAYFORMULA/QUERY spill, e.g. `["B2:B49"]`).

## Writing

Values are interpreted as if typed into the sheet: `"42"` becomes a number, `"2026-07-30"` a date, strings starting with `=` become formulas.

`write` and `clear` preflight their target: if it contains formulas or array-formula output, they exit 1 with JSON naming the exact cells (`formulas`/`computed`) — overwriting spill cells breaks the anchor formula with `#REF!`. On refusal: show the user which formulas are in the way, then either write to a non-formula range or re-run with `--force` — only after the user has confirmed replacing those specific formulas.

## batch-update

Everything without a dedicated command: formatting, borders, freeze rows, insert/delete rows mid-data, rename tabs, merges, charts, conditional formatting. Requests take the numeric `sheetId` from `get`, not the tab name. batch-update has no formula guard — before requests that modify or delete cells, `read` the affected range and check `formulas`/`computed`.

Freeze a header row:

```
sheets batch-update ID --requests '[{"updateSheetProperties": {"properties": {"sheetId": 0, "gridProperties": {"frozenRowCount": 1}}, "fields": "gridProperties.frozenRowCount"}}]'
```

## Ranges and IDs

`Sheet1!A1:C10`, `Sheet1!A:C`, `Sheet1` (whole tab), `A1:C10` (first tab). Tab names containing spaces need single quotes: `'My Tab'!A1:B2`. The spreadsheet ID sits in the URL: `docs.google.com/spreadsheets/d/`**`ID`**`/edit`.

## Common mistakes

| Mistake | Instead |
|---|---|
| Writing into `computed` ranges | Breaks the anchor formula (`#REF!`) — pick another range |
| Tab name where batch-update needs numeric `sheetId` | Get it from `get` |
| Running `login` as a blocking foreground command | The user runs it via `!` prefix |
| Reading `tokens/` or `credentials.json` | Never needed — commands auth themselves |
| Unquoted multi-word tab name in a range | `'My Tab'!A1` |
| Writing to a sheet you have never read | `read` first — column order and formulas are not guessable |
