# Versions, deployments, execution, and logs

Source synchronization and release are separate operations. A push updates HEAD. Bound-script editor runs, menus, custom functions, macros, and triggers use HEAD and normally require no deployment.

## HEAD, version, and deployment

- **HEAD:** mutable current project content. Used by editor runs, triggers, and development-mode deployments.
- **Version:** immutable numbered snapshot. Google currently limits a project to 200 versions; check the live quota.
- **Deployment:** a release configuration that exposes HEAD or a version as a web app, API executable, add-on, or library surface.

Use a versioned deployment for production/public access. Updating an existing deployment to a new version preserves its deployment ID and URL; creating another deployment creates another release identity. Do not create versions on every source push for a bound Sheet application—the version count is finite and the version is unused unless a release surface points to it.

Inspect installed clasp syntax and current state:

```bash
clasp create-version --help
clasp list-versions --help
clasp create-deployment --help
clasp update-deployment --help
clasp list-deployments --help
clasp delete-deployment --help
```

Canonical clasp v3 commands are `create-version`, `list-versions`, `create-deployment`, `update-deployment`, `list-deployments`, and `delete-deployment`. Prefer structured output where supported, but do not assume every command emits the same JSON schema.

Clasp creates a new version when `create-deployment` or `update-deployment` omits `--versionNumber`. Choose exactly one release recipe—do not create a version and then update without passing its number:

- **One step:** `update-deployment DEPLOYMENT_ID` creates one new version and repoints that existing deployment.
- **Two steps:** run `create-version` once, capture version `N`, then run `update-deployment DEPLOYMENT_ID --versionNumber N` so the update reuses it.

For a new deployment, `create-deployment` without a version creates one; passing `--versionNumber N` reuses an existing reviewed version. Confirm the exact installed syntax, and record the version number, deployment ID, description, access mode, executing identity, and verification result.

Deployment creation/update/delete and access changes are release operations. Explain the target and impact and obtain explicit approval. Deleting or archiving a deployment can break external callers; inspect dependencies first.

## Web-app security review

The web-app manifest/deployment controls who can access it and whose authority executes it:

- access can include `MYSELF`, a Workspace domain, authenticated users, or anonymous/public users depending on surface and policy;
- execution is as the accessing user or the deploying user.

Default to the narrowest access. Public/anonymous access or execution as the deployer can expose actions under the deployer's authority and requires a specific threat review. Validate all request parameters, use CSRF/auth controls appropriate to the client, avoid returning sensitive data, and never transmit `ScriptApp.getOAuthToken()` to browser code.

Clasp may not expose every web-app access/execute-as configuration needed for a release. If the pinned CLI cannot express a reviewed setting, use the Apps Script deployment UI rather than guessing a REST payload.

## API executables and `scripts.run`

Remote execution is optional and is not needed for a Sheet menu, button, or trigger. Use it only when a separate agent/backend must call a server function explicitly.

Google requires all of the following:

1. a versioned API-executable deployment;
2. a **standard** Cloud project shared by the script and calling OAuth client;
3. Apps Script API enabled in that Cloud project;
4. user OAuth covering every scope used by the script;
5. an authorized caller allowed by the deployment's `executionApi.access` setting;
6. the API-executable **deployment ID**, function name, and JSON-compatible parameters.

Constraints:

- service accounts cannot authenticate to the Apps Script API executable;
- parameters and return values are strings, numbers, booleans, arrays, or plain objects—no `Date`, function, DOM, or Apps Script service object;
- an execution can last up to six minutes;
- the API cannot create triggers;
- `devMode` runs HEAD and is available only to the script owner;
- active spreadsheet/document/UI methods are unavailable in this context, so callable functions must accept a spreadsheet ID and use `openById()`;
- moving ownership across a domain/shared drive can break execution until redeployment.

Clasp's `run-function` support is not a safe default for production execution. In current clasp source it may pass the project's Script ID where Google's endpoint requires the API-executable deployment ID, and it defaults to development mode. Integration-test the pinned version. If it cannot target the exact deployment, a small direct Apps Script REST caller using a **user** OAuth token is justified for this narrow gap; do not build a second general source-management client.

Never blind-retry a `scripts.run` call after a client timeout. Inspect the Sheet/external idempotency record or execution state first. Design the called function to accept a durable request ID and to return a plain, sanitized result.

## Logging and execution diagnostics

Use the Apps Script **Executions** view as the baseline diagnostic surface. `console` and `Logger` both write to the execution log. Persistent Cloud Logging and Error Reporting are most useful with a standard Cloud project.

Clasp exposes `tail-logs`, but its output is a stream rather than a guaranteed single JSON document and version behavior can be noisy. Do not use indefinite `--watch` in an agent run. Inspect current help, bound the observation period, and never print logs that may contain secrets or personal data.

The Apps Script Processes API reports metadata such as function, execution type, status, start time, and duration—not application log text. `projects.getMetrics` provides aggregate execution/user/failure counts and requires its own scope. Do not add `script.processes` or `script.metrics` merely for convenience.

Use structured, sanitized entries: deployment/version, function, row/request ID, attempt ID, endpoint name, response class, and latency. Do not log access tokens, property values, email addresses, or full request/response bodies. Google's temporary active-user key can correlate users without storing their identities and rotates periodically.

## Release verification

1. Verify remote HEAD matches the intended complete source set.
2. Inspect the target deployment and choose one of the one-version recipes above rather than creating a duplicate deployment or version unintentionally.
3. Confirm the resulting deployment points to exactly the intended new version.
4. Verify access and execute-as identity from a representative authorized account.
5. Run a non-sensitive test with a unique idempotency key.
6. Inspect the execution/log and external/Sheet result.
7. Record the version and deployment ID; do not reveal OAuth tokens or secret configuration.
8. Confirm rollback: repoint the same deployment to a known prior version, rather than editing the immutable version.

Official sources: [deployments](https://developers.google.com/apps-script/concepts/deployments), [versions](https://developers.google.com/apps-script/guides/versions), [deployments API](https://developers.google.com/apps-script/api/reference/rest/v1/projects.deployments), [versions API](https://developers.google.com/apps-script/api/reference/rest/v1/projects.versions), [web apps](https://developers.google.com/apps-script/guides/web), [web-app/API-executable manifest](https://developers.google.com/apps-script/manifest/web-app-api-executable), [execute functions](https://developers.google.com/apps-script/api/how-tos/execute), [`scripts.run`](https://developers.google.com/apps-script/api/reference/rest/v1/scripts/run), [logging](https://developers.google.com/apps-script/guides/logging), [dashboard](https://developers.google.com/apps-script/guides/dashboard), [Processes API](https://developers.google.com/apps-script/api/reference/rest/v1/processes), [metrics](https://developers.google.com/apps-script/api/reference/rest/v1/projects/getMetrics).
