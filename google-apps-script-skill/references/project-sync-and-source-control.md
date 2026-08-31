# Project sync and source control

Clasp is a whole-project synchronization tool, not a remote file editor. The Apps Script API's `projects.updateContent` method clears all existing project files and stores the submitted files as HEAD. Protect collaborative projects with a fetch/compare/push/fetch workflow.

## Establish the local target

Inspect, do not guess:

```bash
git status --short
clasp --version
clasp clone-script --help
clasp pull --help
clasp push --help
clasp show-file-status --help
```

Open and review `.clasp.json`; it identifies the Script ID and local root. It is project configuration rather than an OAuth token and can usually be version-controlled after the target identifiers are reviewed. Never commit `.clasprc.json` or OAuth-client files.

Canonical clasp v3 command names include `create-script`, `clone-script`, `list-scripts`, `pull`, `push`, and `show-file-status`; compatibility aliases may exist. Prefer JSON output where the installed command supports it.

For an existing project, clone into a dedicated project directory using the exact Script ID:

```bash
clasp --user "${CLASP_USER}" clone-script "${SCRIPT_ID}"
```

For a new project, inspect `clasp create-script --help` and set an explicit title, type, and root directory. Omit `--parentId` for standalone. To bind to an existing Sheet, pass its exact Drive/spreadsheet ID with `--parentId`; to create a new Sheet plus bound script, use `--type sheets`. Do not combine those two bound forms. Google's bound-script page contradicts its current clasp guide on creation support, so verify the pinned CLI result and retain **Extensions → Apps Script** as the fallback.

## Define the complete deployable set

Apps Script accepts server source (`.gs`/`.js`), HTML, and the `appsscript.json` manifest. Keep tests, local packages, source maps, credentials, and tool configuration out of the upload.

Review `.claspignore` and then ask clasp what it will send:

```bash
clasp --user "${CLASP_USER}" show-file-status --json
```

`show-file-status` reports local inclusion/ignore state; it is not remote drift detection. Current clasp comparison behavior can miss a remote-only file, then delete it when another local change causes the complete local set to be uploaded. The separate fresh clone and full file-set comparison are mandatory.

At minimum, ignore local-only content such as:

```gitignore
node_modules/**
test/**
tests/**
coverage/**
*.map
.env*
.clasprc.json
credentials*.json
```

Do not paste this mechanically over an existing ignore file. Preserve project-specific source/build layout and confirm that `appsscript.json` and every runtime file remain included.

Apps Script server files share one global namespace. Avoid duplicate global function names across files. Clasp v3 no longer performs TypeScript transpilation; if the project uses TypeScript or modules, run the established local build and point clasp at the reviewed build output/root directory.

## Fetch a remote snapshot without clobbering local work

Never use `clasp pull` in a dirty local project just to learn what is remote. Clone or pull into a separate temporary directory:

```bash
REMOTE_SNAPSHOT="$(mktemp -d)"
cd "${REMOTE_SNAPSHOT}"
clasp --user "${CLASP_USER}" clone-script "${SCRIPT_ID}"
```

Keep the temporary path explicit and remove it only after verification. Compare the remote runtime files with the local deployable set, not with tests or tooling excluded by `.claspignore`.

If a trusted local baseline exists, perform a three-way judgment:

- baseline → local: the intended changes;
- baseline → fresh remote: collaborator or editor changes;
- local → fresh remote: the content a push would overwrite.

Stop when remote drift overlaps the requested change. Apps Script has no documented ETag/precondition for `updateContent`, so refetch immediately before a consequential push.

## Review `appsscript.json` separately

Treat the manifest as security-critical. Inspect:

- explicit `oauthScopes`, with the narrowest scopes that support the code;
- `dependencies.enabledAdvancedServices` and corresponding Cloud APIs;
- `urlFetchWhitelist`, using exact HTTPS path prefixes;
- `webapp` and `executionApi` access/execution identity;
- libraries, Sheets macros, time zone, exception logging, and runtime version.

A new scope, service, host, public access setting, or execute-as identity is not a routine source edit. Explain it and obtain the appropriate authority.

## Push exactly once

Before pushing:

1. Confirm account, Script ID, local root, and environment.
2. Confirm Git state and fresh remote comparison.
3. Inspect `show-file-status` and the full file list.
4. Syntax-check/lint generated JavaScript and run local pure-function tests.
5. Review the manifest and any removed remote files.
6. State that the operation replaces remote HEAD and obtain push authority.

Then run the installed version's normal push command. If `appsscript.json` changed, clasp 3.4.1 prompts only on a TTY; a noninteractive run without `--force` prints “Skipping push” and makes no change. After the required manifest review and explicit push authorization, either let the user accept the interactive prompt or use `--force` for that reviewed manifest update:

```bash
# No manifest change.
clasp --user "${CLASP_USER}" push

# Reviewed manifest change in a noninteractive agent run.
clasp --user "${CLASP_USER}" push --force
```

For `push`, `--force` only bypasses clasp's remote-manifest overwrite prompt. It does not detect or merge remote drift and does not make whole-project replacement safer. Do not use `push --watch` for agent operation: repeated unsupervised replacement makes target, drift, and ambiguous-failure review impossible. Do not enable global symlink traversal unless the project has a reviewed need and every resolved path remains inside the intended source root.

Do not blind-retry a timeout or connection loss. A successful first request followed by a retry can overwrite a collaborator's intervening edit. Fetch remote HEAD and determine whether the intended file set landed.

## Verify after the mutation

Create a second fresh snapshot and compare its complete Apps Script file set to the reviewed local deployable set. Also verify:

- `appsscript.json` is exact;
- no runtime file disappeared unintentionally;
- bound menus/functions/triggers work against HEAD if the task includes execution;
- a versioned deployment still points to its previous immutable version unless a separate release was authorized.

`clasp push` changes HEAD; it does not by itself install triggers, create a version, update a production deployment, or authorize new scopes.

## Destructive and ambiguous operations

`delete-script`, deployment deletion/archival, options that delete unused local or remote files, and a manifest-changing `push --force` require exact target resolution and explicit authority. `push --force` is appropriate only after the manifest review described above. Prefer reversible archiving for deployments when supported. If a mutation returns an ambiguous result, inspect before retrying.

Official sources: [`projects.updateContent`](https://developers.google.com/apps-script/api/reference/rest/v1/projects/updateContent), [`projects.getContent`](https://developers.google.com/apps-script/api/reference/rest/v1/projects/getContent), [clasp guide](https://developers.google.com/apps-script/guides/clasp), [google/clasp commands](https://github.com/google/clasp), [manifest structure](https://developers.google.com/apps-script/manifest), [manifest dependencies](https://developers.google.com/apps-script/manifest/dependencies).
