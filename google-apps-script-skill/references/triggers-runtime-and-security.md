# Triggers, runtime, and security

Trigger choice determines what can call the code, whose authority it uses, whether consent is possible, and whether an event occurs at all. Treat trigger provisioning as environment state outside source control.

## Trigger decision table

| Trigger | Can use authorized services? | Identity | Appropriate use |
| --- | --- | --- | --- |
| Simple `onOpen(e)` / `onEdit(e)` | No | Limited event/current-user context | Add a menu; cheap local validation or marking only |
| Installable open/edit/change/form-submit | Yes | Trigger creator | Authorized reaction to a human Workspace event |
| Time-driven | Yes | Trigger creator | Drain a queue, refresh, batch, or reconcile periodically |
| API/web-app call | Yes, with deployment scopes | API caller or configured web-app identity | Explicit remote invocation, not an edit trigger |

Simple triggers are limited to 30 seconds, cannot use services that require authorization, and generally cannot access other files. Keep `onOpen` to menu setup. A simple `onEdit` queue accepts only two pending events and is not a reliable background worker.

Installable triggers can call authorized services, but they always run as the account that created them—not the person whose edit caused the event. One account cannot see another account's installable triggers. Trigger ownership therefore affects external API identity, spreadsheet access, offboarding, diagnostics, and quota usage.

Use installable **edit** for a human value edit, **change** for structural changes such as inserting a sheet or column, **spreadsheet form-submit** for a linked Form response, and **time-driven** for robust batch processing. Scheduled trigger times can be randomized within a window; do not promise an exact-time SLA.

## Events that do not fire triggers

Apps Script and API requests do not cause Sheets edit triggers to run. `Range.setValue()`, `spreadsheets.values.update`, and the Sheets skill's writes cannot form a trigger chain. Put business logic in a normal function and either:

- call it explicitly after the write;
- have the writer mark a queue row and let a time-driven trigger drain it; or
- invoke a deployed API/web endpoint when that architecture is justified.

Do not rely on a series of triggers recursively causing one another. Google documents a special Form `submitGrades()` exception that can loop; guard it explicitly if used.

## Provision triggers idempotently

The Apps Script REST API and `scripts.run` cannot create triggers. Provision them manually in the Apps Script editor or through a reviewed installer function using `ScriptApp.newTrigger()`.

An installer should inventory `ScriptApp.getProjectTriggers()` for the current user and match handler, event type, and target before creating anything. The `Trigger` API does not expose a clock trigger's cadence, so matching only handler plus `CLOCK` cannot prove that a five-minute schedule is correct. Manage the installed trigger's unique ID and deliberately recreate that managed trigger when applying a desired cadence. Running the installer is a side effect and requires explicit authority; pushing the installer source is not installation.

Example for a standalone queue worker:

```javascript
function installQueueTrigger() {
  const handler = 'sendReadyRows';
  const property = 'QUEUE_TRIGGER_ID';
  const properties = PropertiesService.getScriptProperties();
  const managedId = properties.getProperty(property);
  const triggers = ScriptApp.getProjectTriggers();
  const managed = triggers.find(trigger => trigger.getUniqueId() === managedId);
  const unmanagedForHandler = triggers.filter(trigger =>
    trigger.getHandlerFunction() === handler &&
    trigger.getEventType() === ScriptApp.EventType.CLOCK &&
    trigger.getUniqueId() !== managedId);

  if (unmanagedForHandler.length > 0) {
    throw new Error('Unmanaged clock trigger exists for the queue handler; inspect it first.');
  }
  if (managed) ScriptApp.deleteTrigger(managed);

  const created = ScriptApp.newTrigger(handler).timeBased().everyMinutes(5).create();
  properties.setProperty(property, created.getUniqueId());
}
```

This installer is a deliberate apply operation: rerunning it replaces only the trigger whose ID the script recorded, ensuring the desired cadence without guessing. It stops on an untracked clock trigger for the same handler rather than deleting or duplicating it. Have the durable trigger-owner account run it interactively, then confirm the new trigger and record its owner, target, schedule, and purpose outside the source code. Explicit manifests need `https://www.googleapis.com/auth/script.scriptapp`. If code adds a new OAuth scope, the owner must open/run the script and reauthorize; a background trigger cannot show the consent prompt and will fail until this happens.

## Concurrency and ambiguous side effects

Use `LockService` to prevent two executions from claiming the same Sheet work:

- document lock for one bound document;
- script lock for a standalone worker or script-wide resource;
- user lock only when the protected state is intentionally per-user.

Use bounded `tryLock()`/`waitLock()`, perform the smallest atomic Sheet claim/update, call `SpreadsheetApp.flush()` before releasing a lock after writes, and release in `finally`. Do not hold a lock across slow network calls. Mark rows `PROCESSING`, release the lock, call the API, then reacquire briefly and locate the record by durable row/idempotency key.

A lock cannot resolve an external timeout: the remote system may have committed even when Apps Script did not receive a response. Use an API-supported idempotency key and a reconciliation operation. Do not blind-retry side effects.

## Runtime identity and least privilege

- A menu handler/manual editor run normally acts as the interactive user who authorized it.
- An installable trigger acts as its creator.
- A web app acts as either the accessing user or deployer, according to its deployment.
- An API executable acts under the authorized API caller, subject to the script's declared scopes and access setting.
- Simple triggers may not reliably reveal a user and run in a restricted authorization mode.

Prefer `spreadsheets.currentonly`/`@OnlyCurrentDoc` for a trusted bound application that only needs its container. `SpreadsheetApp.openById()` requires full `spreadsheets`. With explicit scopes, add `script.external_request` for URL Fetch and only the scopes actually needed by advanced services or trigger-management code.

Review `appsscript.json` after every scope-affecting code change. Granular OAuth can let an interactive user deny individual scopes; handle missing authorization deliberately. Background code must not depend on a prompt appearing mid-run.

## Secrets and editor trust

Do not confuse storage with isolation:

- Script Properties keep values out of Git and cells but are script-wide.
- User Properties separate values by effective/current user but do not create a general vault.
- Bound script access follows the container; Sheet editors can edit bound code.

Therefore, a bound project containing a shared API token is appropriate only when every script editor is trusted with it. Otherwise use a separately ACL'd standalone worker or external service with a real secret manager. Also validate all Sheet data as untrusted input: a less-privileged editor may be able to change the rows that a privileged trigger creator later sends.

Never log tokens, authorization headers, full sensitive request/response bodies, email addresses, or property values. Use durable row/attempt IDs and sanitized status metadata. For production, Cloud Logging provides persistent structured logs; Google offers temporary active-user keys for privacy-preserving correlation.

## Quotas are architecture inputs

Check the live [Apps Script quotas](https://developers.google.com/apps-script/guides/services/quotas) during design and incident response. At the time this skill was researched, notable limits included:

- six minutes per ordinary execution and 30 seconds per custom function;
- URL Fetch daily quotas by consumer/Workspace account and 50 MB request/response sizes;
- daily aggregate trigger-runtime quotas;
- 20 triggers per user per script;
- per-user and per-script simultaneous execution limits.

Do not encode these numbers as permanent business guarantees. Quotas can change, differ by account, and stop execution with exceptions. Batch work, checkpoint progress, bound queue size, and design a retry/reconciliation path.

Official sources: [simple triggers](https://developers.google.com/apps-script/guides/triggers), [installable triggers](https://developers.google.com/apps-script/guides/triggers/installable), [event objects](https://developers.google.com/apps-script/guides/triggers/events), [`ScriptApp`](https://developers.google.com/apps-script/reference/script/script-app), [`Trigger`](https://developers.google.com/apps-script/reference/script/trigger), [trigger builder](https://developers.google.com/apps-script/reference/script/trigger-builder), [authorization](https://developers.google.com/apps-script/guides/services/authorization), [`LockService`](https://developers.google.com/apps-script/reference/lock/lock-service), [quotas](https://developers.google.com/apps-script/guides/services/quotas), [logging](https://developers.google.com/apps-script/guides/logging), [collaboration](https://developers.google.com/apps-script/guides/collaborating).
