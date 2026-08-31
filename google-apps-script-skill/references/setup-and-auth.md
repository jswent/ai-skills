# Setup, authentication, and Cloud-project context

Use this reference before the first Apps Script operation in a task, when changing accounts, or when deciding between the Google-managed default Cloud project and a standard Google Cloud project.

## Inspect the local tools first

```bash
command -v node
node --version
command -v clasp
clasp --version
clasp --help
```

This skill was researched against `@google/clasp` 3.4.1, released 2026-08-28. Do not silently upgrade an existing project. Its package declares Node.js 20 or newer; prefer Node 22 LTS or newer because the repository's troubleshooting guidance and recent dependency fixes target newer runtimes. Read the selected release notes and honor the package's declared engine.

If clasp is absent, installing it globally is a machine mutation and requires the user's authority:

```bash
npm install --global @google/clasp@3.4.1
```

Prefer a pinned, tested version for shared automation. Version 3.4.0 added important OAuth, credential-file, path-traversal, and atomic-write hardening; do not standardize new automation on an older 3.x release. Version 3.4.1 fixes `rootDir` being applied twice during create/clone/pull. Run `clasp help COMMAND` or `clasp COMMAND --help` before using a flag that is not already established in the project.

## Two separate enablement gates

Project management through clasp requires both normal OAuth consent and the signed-in user's account-level **Google Apps Script API** setting:

1. Open [Apps Script user settings](https://script.google.com/home/usersettings).
2. Enable **Google Apps Script API** access for the intended account.
3. Wait briefly for the setting to propagate before retrying clasp.

This user setting authorizes API clients to manage the user's scripts; it is not the same as enabling `script.googleapis.com` in a standard Google Cloud project. Execution-only `scripts.run` calls do not use this account-level management switch.

## Authenticate a named human account

Check the installed syntax first:

```bash
clasp login --help
clasp show-authorized-user --help
```

Then let the user complete the browser consent flow. With clasp v3, use a stable named login when multiple Google accounts are possible:

```bash
clasp login --user work
clasp --user work show-authorized-user --json
```

Always pass the selected account consistently. Do not assume the browser's currently selected Google account matches the desired script owner or deployment identity.

Clasp owns its authorization configuration, normally including `.clasprc.json` in the user's profile. Never read or print that file. Never commit `.clasprc.json`, a downloaded OAuth-client JSON file, or token material. A browser login is user-driven; do not capture or relay authorization codes.

The default clasp OAuth client requests broad management scopes for Apps Script projects/deployments/web apps plus supporting Drive, service-management, logging, user-information, and Cloud access. Keep it separate from the narrower credential store used by `google-sheets-skill`. Do not use clasp's experimental Application Default Credentials/service-account path; clasp project management and Apps Script API executables are user-OAuth workflows.

If an organization requires a private OAuth client, follow the current clasp `--creds` documentation and enable the APIs required by the selected clasp version. Do not place the client secret in the source repository or run credential setup from a directory where clasp may create a local auth file. The current clasp project documents Apps Script, Service Usage, Drive, and Cloud Logging APIs for full functionality.

## Default versus standard Cloud project

Every Apps Script project has an associated Cloud project.

Use the Google-managed **default Cloud project** for ordinary private bound-Sheet applications that need menus, triggers, custom functions, sidebars, and `UrlFetchApp` but no external execution or production Cloud controls.

Use a user-managed **standard Cloud project** when the application needs one or more of these:

- execution through the Apps Script API (`scripts.run`);
- OAuth verification or external publication;
- Google Cloud console access to persistent Cloud Logging/Error Reporting;
- manual API configuration, billing, IAM, or durable multi-owner administration;
- a production web app, add-on, or other application whose Cloud ownership must be managed explicitly.

Changing from a default project to a standard project deletes the default association and cannot simply be reversed. Users must reauthorize, and advanced services/APIs can require re-enablement. Inspect the current project, explain the ownership and authorization impact, and obtain explicit approval before switching.

For a standard project:

```bash
command -v gcloud
gcloud version
gcloud auth list --filter=status:ACTIVE --format=json
gcloud projects describe "${PROJECT_ID}" --format=json
gcloud services list --enabled --project="${PROJECT_ID}" --format=json
```

Enable only APIs actually required by the design, only with authorization. An Apps Script advanced service must be enabled both in `appsscript.json` and, for a standard project, as the corresponding Google API in the Cloud project.

Use durable ownership: multiple Cloud-project owners, preferably through an appropriate Google Group, and a deployment identity that will not disappear with one employee. Moving script ownership across domains or shared drives can require redeployment.

## OAuth audience and verification

An internal application used only within one Google Workspace customer is generally treated differently from an external application. An external production app that requests sensitive or restricted scopes can require OAuth verification; do not infer verification status from a scope name alone. Inspect the standard Cloud project's consent-screen audience, publishing status, declared scopes, domains, and user type.

Google's testing audience is limited and authorizations for scopes beyond basic identity normally expire after seven days. Unverified external applications can show a warning and are subject to a lifetime new-user cap. If the design may leave one Workspace domain or become public, choose the standard Cloud project and durable ownership early, then follow Google's current verification guidance before rollout.

## Resolve the project identifiers

- **Script ID:** Apps Script editor → Project Settings. Used by clasp and the Apps Script API.
- **Spreadsheet ID:** the value between `/d/` and `/edit` in a Sheets URL. Used by `SpreadsheetApp.openById()` and the Sheets API.
- **Cloud project number/ID:** Project Settings and Google Cloud console. Used for APIs, OAuth, logging, IAM, and billing.
- **Deployment ID:** created for a web app, add-on, or API executable. It is not a Script ID or version number.

Current clasp 3.4.1 and Google's current clasp guide support both bound-project creation forms. Inspect `clasp create-script --help`, resolve the account and exact target first, and do not combine `--type sheets` with `--parentId`:

```bash
# Attach a new script to this existing Sheet Drive file.
clasp --user "${CLASP_USER}" create-script --title "${SCRIPT_TITLE}" \
  --parentId "${SPREADSHEET_ID}"

# Create a new Sheet and its bound script together.
clasp --user "${CLASP_USER}" create-script --title "${SCRIPT_TITLE}" --type sheets
```

`--parentId` is the Drive file/container ID—the spreadsheet ID for Sheets—not a Cloud-project parent. Google's container-bound guide still says clasp cannot create bound scripts, so treat the installed pinned CLI/API result as authoritative for the operation and use **Extensions → Apps Script** as the safe fallback. In every path, read back the new Script ID and container before editing or pushing.

## Troubleshooting order

1. Confirm the intended Google account and that it can open the script in the Apps Script editor.
2. Confirm the account-level Apps Script API setting.
3. Run `clasp --user "${CLASP_USER}" show-authorized-user --json` without inspecting token files.
4. Confirm the Script ID, local `.clasp.json`, and standard Cloud project if one is required.
5. Inspect the precise API error. Do not "fix" authorization by adding broad scopes or changing Cloud projects without reviewing the impact.

Official sources: [clasp guide](https://developers.google.com/apps-script/guides/clasp), [clasp 3.4.1 release](https://github.com/google/clasp/releases/tag/clasp-v3.4.1), [clasp package engine](https://github.com/google/clasp/blob/clasp-v3.4.1/package.json), [clasp 3.4.0 security changes](https://github.com/google/clasp/releases/tag/clasp-v3.4.0), [enable Apps Script API access](https://developers.google.com/apps-script/api/how-tos/enable), [Cloud projects for Apps Script](https://developers.google.com/apps-script/guides/cloud-platform-projects), [advanced services](https://developers.google.com/apps-script/guides/services/advanced), [collaboration](https://developers.google.com/apps-script/guides/collaborating), [Apps Script client verification](https://developers.google.com/apps-script/guides/client-verification), [OAuth app verification](https://support.google.com/cloud/answer/13463073), [google/clasp](https://github.com/google/clasp).
