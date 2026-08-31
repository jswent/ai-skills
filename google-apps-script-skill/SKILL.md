---
name: google-apps-script-skill
description: Use when developing, syncing, running, deploying, or troubleshooting Google Apps Script, especially scripts attached to Google Sheets for menus, triggers, custom functions, sidebars, macros, JSON API calls, or Connected Sheets automation. Not for ordinary cell edits or BigQuery administration alone.
allowed-tools: Bash, Read, Write, Edit
---

# Google Apps Script

Use Google's `@google/clasp` CLI as the primary backend for source, manifest, version, deployment, and log operations. `clasp` calls the Apps Script API and keeps the project in normal local files; do not add a Python wrapper or another OAuth/token store for ordinary work. Use `gcloud` only for the surrounding standard Google Cloud project, API enablement, IAM, and Cloud Logging when those are actually required.

`clasp` is maintained in Google's GitHub organization but is not an officially supported Google product. Inspect the installed version and command help before relying on version-sensitive syntax.

Do not use the experimental `clasp mcp` server as the primary agent backend. Its current surface covers only create/clone/list/pull/push, omits account verification, remote-drift review, versions, deployments, execution, and logs, and its push path does not provide this skill's whole-project safety workflow. A narrow direct REST client is justified only for a verified CLI gap such as targeting the correct API-executable deployment with `scripts.run`.

## Route the task

Read only the references needed for the request:

| Task | Reference |
| --- | --- |
| Install, authenticate, choose an account or Cloud project, enable APIs | [setup-and-auth.md](references/setup-and-auth.md) |
| Clone/create, pull, diff, ignore files, push, verify remote content | [project-sync-and-source-control.md](references/project-sync-and-source-control.md) |
| Convert Sheet rows to JSON and call an HTTP API; menus, sidebars, custom functions | [sheets-and-http-apis.md](references/sheets-and-http-apis.md) |
| Simple/installable triggers, identities, authorization, locks, quotas, secrets | [triggers-runtime-and-security.md](references/triggers-runtime-and-security.md) |
| HEAD, versions, deployments, web apps, API executables, `scripts.run`, logs | [versions-deployments-and-execution.md](references/versions-deployments-and-execution.md) |
| Connected Sheets or direct BigQuery advanced-service use | [bigquery-and-connected-sheets.md](references/bigquery-and-connected-sheets.md) |

## Choose the project shape

Use a **container-bound script** when the application needs the active spreadsheet, custom menus, dialogs, sidebars, custom functions, or macros tied to one workbook. Current clasp can create one against an existing Sheet with `create-script --parentId` or create a new Sheet/container with `--type sheets`; inspect the installed help and use the Sheet's **Extensions → Apps Script** UI as a fallback because Google's bound-script page still contradicts its current clasp guide. After creation, a spreadsheet ID is still not the Apps Script **Script ID**.

Use a **standalone script** when it operates across several spreadsheets, runs mainly in the background, or must keep source and script properties away from the Sheet's general editor population. Open spreadsheets explicitly with `SpreadsheetApp.openById()` and create any installable triggers for specific spreadsheet IDs.

Use an **external backend** when untrusted Sheet editors must not be able to obtain or exercise a high-value credential. Script Properties remove secrets from source control, but they are not a security boundary against people who can edit and run the same bound script.

## Coordinate with the other Google skills

- Use `google-sheets-skill` to inspect input ranges, formulas, protections, data sources, and final workbook state. Use this skill for script source, manifests, triggers, runtime behavior, and deployments.
- Use `google-bigquery-skill` for SQL, dry runs, bytes billed, datasets, jobs, IAM, billing-project choices, and other BigQuery resources. This skill covers only the Apps Script or Connected Sheets integration layer.
- A value written through the Sheets API or by another script does **not** fire a Sheets `onEdit` trigger. If an agent write must start processing, invoke an explicit function, enqueue work, or use a time-driven trigger.

## Non-negotiable workflow

1. **Resolve the target.** Record the authorized clasp account, Script ID, local project root, deployment ID if relevant, spreadsheet ID, Cloud project, and environment. Do not infer one identifier from another.
2. **Inspect before editing.** Read the local Git state and fetch a fresh remote snapshot into a separate temporary directory. Never run `clasp pull` over uncommitted local work merely to inspect remote HEAD.
3. **Detect drift.** Compare the full deployable file set and review `appsscript.json` separately. Stop if remote collaborators changed content after the local baseline or if the target is ambiguous.
4. **Edit and test locally.** Keep generated output separate from source, lint or syntax-check it, and remember that Apps Script services exist only in the Apps Script runtime.
5. **Review the upload set.** Inspect `.clasp.json`, `.claspignore`, `clasp show-file-status`, every OAuth scope, advanced service, URL allowlist entry, web-app/API-executable setting, and file deletion.
6. **Authorize the mutation.** A push replaces the remote project's complete file set. Trigger installation, API enablement, Cloud-project changes, deployments, access expansion, and deletion are separate side effects and need specific authority.
7. **Push once, then verify.** Do not blind-retry after a timeout. Fetch a new remote snapshot first, determine whether the change landed, and compare remote HEAD with the intended local set.

The Apps Script API's `projects.updateContent` operation clears the existing remote files and stores the submitted set as HEAD. There is no documented per-file patch or ETag precondition. Treat every `clasp push` as a whole-project replacement, even when one local file changed.

## Default application pattern for Sheet → JSON → API

For the common Sheet-powered application:

1. Give the input table a stable contract: fixed headers or named ranges, a durable row ID, a status column, and validation.
2. Let an authorized menu command or an installable/time-driven trigger select `READY` rows. Do not perform side-effecting HTTP calls from a custom function or a simple `onEdit` trigger.
3. Read the range once, reject blank/duplicate headers, normalize dates and blanks deliberately, and turn rows into plain objects.
4. Send JSON with `UrlFetchApp` over HTTPS. Keep the token in a property or stronger secret backend, restrict destinations with `urlFetchWhitelist`, and never log credentials or sensitive bodies.
5. Use an idempotency key, bounded retries only for safe/transient failures, `LockService` for concurrent runs, and batched status/result writes.
6. Verify the changed rows with the Sheets skill and inspect Apps Script executions/logs without exposing payload data.

See [sheets-and-http-apis.md](references/sheets-and-http-apis.md) for the implementation pattern and its trust-boundary choices.

## Safety boundaries

- Never read, print, commit, or transmit `.clasprc.json`, OAuth client secrets, access/refresh tokens, API keys, or Script/User Property values. Let the owning CLI or runtime consume them.
- Do not put secrets in source, manifests, command arguments, logs, Sheet cells, HTML sent to a sidebar, or error messages.
- Require an explicit security review before public web-app access, execution as the deployer, new sensitive/restricted scopes, or moving from a default to a standard Cloud project.
- Trigger code runs without an interactive consent screen. After adding scopes, the trigger creator must reauthorize interactively before background runs can succeed.
- Prefer HEAD for bound Sheet menus, custom functions, and triggers. Create immutable versions and deployments only for a real release surface such as a web app, add-on, library, or API executable.
- Check current Google quotas and the installed CLI help rather than treating numeric limits or flags in examples as permanent.

## Primary documentation

- [Google's clasp guide](https://developers.google.com/apps-script/guides/clasp)
- [google/clasp repository](https://github.com/google/clasp)
- [Apps Script API overview and reference](https://developers.google.com/apps-script/api/)
- [Apps Script manifests](https://developers.google.com/apps-script/manifest)
- [Apps Script best practices](https://developers.google.com/apps-script/guides/support/best-practices)
