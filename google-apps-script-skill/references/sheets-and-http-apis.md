# Google Sheets and HTTP APIs

Use this reference for Sheet-powered applications that read structured rows, serialize them as JSON, call an external API, and write a result or processing status back to the workbook.

## Select the invocation model

| Need | Use | Why |
| --- | --- | --- |
| A user deliberately sends selected/ready data | Bound-script custom menu or button handler | Interactive authorization and clear user intent |
| A human edit must start authorized work | Installable edit/form-submit trigger | It can use authorized services and has an event object |
| Reliable background processing | Time-driven trigger draining requested/`READY` work | Batches work and does not depend on edit-trigger semantics |
| Pure, idempotent lookup used like a formula | Vectorized custom function | Acceptable only without side effects |
| Less-trusted Sheet editors | Restricted standalone worker or external backend | Keeps credential-bearing code outside the bound project's editor ACL |

A simple `onOpen` may add a menu; the selected menu function then performs the authorized operation. Do not call an authenticated external API from a simple `onEdit`: simple triggers cannot use services that require authorization. Do not use a custom function for a side-effectful POST: custom functions can recalculate, run anonymously, cannot prompt for authorization, cannot edit arbitrary cells, and have a 30-second limit.

When users need a menu but Sheet editors are outside the credential trust boundary, split the application: a thin bound menu validates the selection and sets an editor-writable `submit_requested` marker, while a separately ACL'd standalone time-driven worker opens the Sheet by ID and performs the authenticated call. Protect the worker-owned status/config columns, treat every editable payload cell as untrusted input, and make the worker validate authorization/business rules rather than trusting the bound UI.

Sheets API and Apps Script writes do not fire edit triggers. If an agent sets `submit_requested` or writes `READY`, use a time-driven queue worker or explicitly invoke the worker rather than expecting `onEdit` to run.

## Define the Sheet as an application contract

Prefer a named range or a configured bounded tab/range. Require:

- a nonblank, unique header row;
- a stable `row_id` independent of the row number;
- an `idempotency_key` retained across ambiguous retries;
- a protected `payload_hash` that binds that key to the exact outbound operation;
- explicit states such as `READY`, `PROCESSING`, `SENT`, `RETRY`, `RECONCILE`, and `ERROR`;
- lease fields such as `claimed_at`, `lease_expires_at`, `claimed_by`, and `attempt_count` so interrupted work is detectable;
- controlled result fields such as `http_status`, `remote_id`, and a sanitized `error`;
- protected configuration/control columns and data validation where appropriate.

`Range.getValues()` returns typed values: numbers, booleans, strings, dates, and `""` for blanks. Use it when the API wants typed data. Use `getDisplayValues()` only when the contract deliberately wants locale-formatted strings. Normalize dates, blanks, and formulas explicitly before `JSON.stringify()`; a useful default is an ISO-8601 UTC string for `Date` and `null` for blank, but the API contract controls the decision.

Keep the spreadsheet and script time zones aligned or document the conversion. Google identifies differing time zones as a frequent source of bugs.

Read the input range once, transform it in memory, and batch result writes. Avoid alternating spreadsheet and network calls row by row. `setValues()` requires a matching two-dimensional array and interprets strings beginning with `=` as formulas; prefix formula-like untrusted response text before writing it to a cell.

## HTTP request rules

For a JSON POST:

```javascript
const response = UrlFetchApp.fetch(endpoint, {
  method: 'post',
  contentType: 'application/json',
  payload: JSON.stringify(body),
  headers: {
    Authorization: `Bearer ${token}`,
    'Idempotency-Key': idempotencyKey,
  },
  muteHttpExceptions: true,
});
```

- Require HTTPS and leave certificate validation enabled.
- With explicit scopes, include `https://www.googleapis.com/auth/script.external_request`.
- Restrict hosts and paths with `urlFetchWhitelist`; versioned deployments require an allowlist.
- Check `getResponseCode()` and validate the expected response shape before parsing or writing it.
- Treat `429` and `5xx` as potentially transient, but retry only with bounded backoff and an idempotency contract. Never blindly retry a non-idempotent POST after a timeout.
- `fetchAll()` is useful only when requests are independent and both the remote rate limit and Apps Script quota are respected.
- URL Fetch originates from Google's shared outbound IP pools; consult the current linked ranges if the API uses an IP allowlist.
- `UrlFetchApp.getRequest()` includes headers and payload. It is safe only as an in-memory preview; never log it without redacting secrets and sensitive data.

For a generic third-party OAuth flow, Apps Script has no built-in generic OAuth client. Google points to the maintained `googleworkspace/apps-script-oauth2` library. Adding a library is a supply-chain and scope decision; inspect and pin it rather than silently adding it.

## Credential and trust-boundary choices

Store endpoint configuration and, for trusted project editors, a token in current `PropertiesService` rather than source or cells. Property values are strings. Configure them through Apps Script Project Settings or an authorized setup function without printing them.

- `ScriptProperties`: shared by all users of the script.
- `UserProperties`: values for the current/effective user.
- `DocumentProperties`: document/add-on scoped and unavailable in some standalone contexts.

Properties protect against accidental Git/Sheet exposure, not malicious or curious script editors. A bound project inherits the Sheet's editor access, so any editor who can change and run code can attempt to retrieve its properties. If that is outside the trust model, put the worker in a separately ACL'd standalone project or external backend. For strong secret isolation, rotation, and audit, use an external service such as Cloud Run with a proper secret manager instead of trying to turn a Sheet into a vault.

Never place tokens in query strings, logs, thrown messages, sidebar HTML/client JavaScript, API error cells, or `appsscript.json`.

Track claim time and attempt count in a production queue. Reconcile stale `PROCESSING` rows by idempotency key before moving them to `RETRY`; never reset them blindly, because the external API might have committed after the Apps Script request timed out. Bind the key to a protected canonical payload hash. If editable payload data changes after a claim or before a retry, reconcile the old operation and issue a new key rather than reusing one key for different data.

### Split-project pattern for less-trusted Sheet editors

Keep two separate Apps Script projects; neither needs a versioned deployment resource merely to run a menu or time-driven trigger:

1. The **bound UI shim** contains `onOpen` and a menu handler only. It validates the selected rows against a fixed schema and sets an editor-writable request marker such as `submit_requested`. It has no API credential, `UrlFetchApp` code/scope, or trigger-management privilege.
2. The **standalone worker** is shared only with integration maintainers. It stores the token in its own Script Properties, opens the workbook by an explicit spreadsheet ID, validates the payload and business authorization again, claims requested rows into protected internal status/lease columns, and drains them from a time-driven trigger.

Use `LockService.getScriptLock()` in the standalone worker, not a document lock. Give its manifest the full `spreadsheets` and `script.external_request` scopes. If code installs the trigger, it also needs `https://www.googleapis.com/auth/script.scriptapp`; otherwise install the trigger manually and omit installer code/scope. This split keeps the menu experience while preventing general Sheet editors from reading or changing credential-bearing code.

## Queue-worker reference skeleton

This bound-script example demonstrates the contract and safety shape. It intentionally performs one batch request and **does not retry automatically**; adapt the response schema and retry behavior only after reviewing the external API's idempotency contract. It assumes the receiving batch endpoint enforces each row's `idempotency_key` and returns exactly one successful result shaped like `{"idempotency_key":"…","ok":true,"remote_id":"…"}` for every row. A request-level `Idempotency-Key` header is not a substitute unless the API explicitly defines batch semantics for it.

Set `API_ENDPOINT` and `API_TOKEN` as Script Properties. All editors of this bound script must be trusted with that credential. The example's `Outbound` tab contains `row_id`, the fixed payload headers `sku` and `quantity`, an editor-writable Boolean checkbox column `submit_requested`, then these contiguous worker-owned columns in exactly this order: `status`, `idempotency_key`, `claim_token`, `payload_hash`, `claimed_at`, `lease_expires_at`, `claimed_by`, `attempt_count`, `http_status`, `remote_id`, `error`. Protect the header and worker-owned columns.

```javascript
const APP = Object.freeze({
  sheetName: 'Outbound',
  batchSize: 25,
  leaseMinutes: 15,
  requestHeader: 'submit_requested',
  payloadHeaders: Object.freeze(['sku', 'quantity']),
  controlHeaders: Object.freeze([
    'status', 'idempotency_key', 'claim_token', 'payload_hash', 'claimed_at',
    'lease_expires_at', 'claimed_by', 'attempt_count', 'http_status',
    'remote_id', 'error',
  ]),
});

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('API')
    .addItem('Process requested rows', 'sendReadyRows')
    .addToUi();
}

function sendReadyRows() {
  const config = requireApiConfig_();
  const claimed = claimReadyRows_();
  if (claimed.length === 0) return;

  let outcome;
  try {
    outcome = postClaimedRows_(claimed, config);
  } catch (error) {
    // A transport or response failure can be ambiguous after the request starts.
    outcome = {
      status: 'RETRY',
      httpStatus: '',
      remoteIds: {},
      error: 'Request outcome is ambiguous; reconcile by idempotency key before retrying.',
    };
  }
  finishClaimedRows_(claimed, outcome);
}

function requireApiConfig_() {
  const properties = PropertiesService.getScriptProperties();
  const endpoint = properties.getProperty('API_ENDPOINT');
  const token = properties.getProperty('API_TOKEN');
  if (!endpoint || !token) throw new Error('Required API configuration is missing.');
  if (!endpoint.startsWith('https://')) throw new Error('API_ENDPOINT must use HTTPS.');
  return {endpoint, token};
}

function claimReadyRows_() {
  const lock = LockService.getDocumentLock();
  lock.waitLock(5000);
  try {
    const sheet = requireSheet_();
    const values = sheet.getDataRange().getValues();
    const schema = requireSchema_(values);
    const controls = readControlBlock_(values, schema);
    const duplicateRowIds = duplicateValues_(values, schema.row_id);
    const duplicateKeys = duplicateValues_(values, schema.idempotency_key);
    const claimed = [];
    let changed = false;
    const workerKey = Session.getTemporaryActiveUserKey();
    const claimDate = new Date();
    const claimTime = claimDate.toISOString();
    const leaseExpiry = new Date(
      claimDate.getTime() + APP.leaseMinutes * 60 * 1000,
    ).toISOString();

    for (let i = 1; i < values.length && claimed.length < APP.batchSize; i += 1) {
      const status = String(values[i][schema.status]).trim().toUpperCase();
      if (values[i][schema[APP.requestHeader]] !== true || !['', 'READY'].includes(status)) {
        continue;
      }

      try {
        const rowId = String(values[i][schema.row_id]).trim();
        if (!rowId) throw new Error(`Missing row_id at sheet row ${i + 1}`);
        if (duplicateRowIds.has(rowId)) {
          throw new Error(`Duplicate row_id at sheet row ${i + 1}`);
        }

        const existingKey = String(values[i][schema.idempotency_key]).trim();
        if (existingKey && duplicateKeys.has(existingKey)) {
          throw new Error(`Duplicate idempotency_key at sheet row ${i + 1}`);
        }
        const key = existingKey || Utilities.getUuid();
        const claimToken = Utilities.getUuid();
        const attempt = Number(values[i][schema.attempt_count] || 0);
        if (!Number.isInteger(attempt) || attempt < 0) {
          throw new Error(`Invalid attempt_count at sheet row ${i + 1}`);
        }
        const body = rowToObject_(schema, values[i]);
        validateOutboundRow_(body, i + 1);
        const operation = outboundOperation_(rowId, key, body);
        const payloadHash = payloadHash_(operation);
        const existingHash = String(values[i][schema.payload_hash]).trim();
        if (attempt > 0 && existingHash !== payloadHash) {
          setControl_(controls, i - 1, 'status', 'RECONCILE');
          setControl_(
            controls,
            i - 1,
            'error',
            'Payload changed for an existing operation; reconcile it and create a new key.',
          );
          changed = true;
          continue;
        }

        setControl_(controls, i - 1, 'status', 'PROCESSING');
        setControl_(controls, i - 1, 'idempotency_key', key);
        setControl_(controls, i - 1, 'claim_token', claimToken);
        setControl_(controls, i - 1, 'payload_hash', payloadHash);
        setControl_(controls, i - 1, 'claimed_at', claimTime);
        setControl_(controls, i - 1, 'lease_expires_at', leaseExpiry);
        setControl_(controls, i - 1, 'claimed_by', workerKey);
        setControl_(controls, i - 1, 'attempt_count', attempt + 1);
        setControl_(controls, i - 1, 'http_status', '');
        setControl_(controls, i - 1, 'remote_id', '');
        setControl_(controls, i - 1, 'error', '');
        claimed.push({
          rowId,
          idempotencyKey: key,
          claimToken,
          payloadHash,
          operation,
        });
      } catch (error) {
        const message = error && error.message ? error.message : 'Invalid outbound row.';
        setControl_(controls, i - 1, 'status', 'ERROR');
        setControl_(controls, i - 1, 'error', safeCellText_(message));
      }
      changed = true;
    }

    if (changed) {
      writeControlBlock_(sheet, schema, controls);
      SpreadsheetApp.flush();
    }
    return claimed;
  } finally {
    lock.releaseLock();
  }
}

function postClaimedRows_(claimed, config) {
  const response = UrlFetchApp.fetch(config.endpoint, {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify({
      rows: claimed.map(item => item.operation),
    }),
    headers: {Authorization: `Bearer ${config.token}`},
    muteHttpExceptions: true,
  });
  const code = response.getResponseCode();
  if (code < 200 || code >= 300) {
    return {
      status: code === 429 || code >= 500 ? 'RETRY' : 'ERROR',
      httpStatus: code,
      remoteIds: {},
      error: `API returned HTTP ${code}.`,
    };
  }

  const headers = response.getHeaders();
  const contentType = String(headers['Content-Type'] || headers['content-type'] || '');
  if (!contentType.toLowerCase().includes('application/json')) {
    return {
      status: 'RETRY',
      httpStatus: code,
      remoteIds: {},
      error: 'Successful response was not JSON; reconcile before retrying.',
    };
  }
  const parsed = JSON.parse(response.getContentText() || '{}');
  if (!Array.isArray(parsed.results)) {
    return {
      status: 'RETRY',
      httpStatus: code,
      remoteIds: {},
      error: 'Successful response omitted results; reconcile before retrying.',
    };
  }
  if (parsed.results.some(item => {
    const remoteIdType = item && typeof item.remote_id;
    return !item || typeof item !== 'object' || item.ok !== true ||
      !['string', 'number'].includes(remoteIdType) || !String(item.remote_id).trim();
  })) {
    return {
      status: 'RETRY',
      httpStatus: code,
      remoteIds: {},
      error: 'Response results were malformed; reconcile before retrying.',
    };
  }
  const resultKeys = parsed.results.map(item => String(item.idempotency_key || ''));
  if (resultKeys.some(key => !key) ||
      new Set(resultKeys).size !== resultKeys.length ||
      resultKeys.length !== claimed.length) {
    return {
      status: 'RETRY',
      httpStatus: code,
      remoteIds: {},
      error: 'Response results were missing, extra, or duplicated; reconcile before retrying.',
    };
  }
  const remoteIds = Object.fromEntries(
    parsed.results.map(item => [String(item.idempotency_key), item.remote_id]),
  );
  if (claimed.some(item =>
    !Object.prototype.hasOwnProperty.call(remoteIds, item.idempotencyKey))) {
    return {
      status: 'RETRY',
      httpStatus: code,
      remoteIds,
      error: 'Successful response omitted one or more rows; reconcile before retrying.',
    };
  }
  return {status: 'SENT', httpStatus: code, remoteIds, error: ''};
}

function finishClaimedRows_(claimed, outcome) {
  const byKey = new Map(claimed.map(item => [item.idempotencyKey, item]));
  const lock = LockService.getDocumentLock();
  lock.waitLock(5000);
  try {
    const sheet = requireSheet_();
    const values = sheet.getDataRange().getValues();
    const schema = requireSchema_(values);
    const controls = readControlBlock_(values, schema);

    for (let i = 1; i < values.length; i += 1) {
      const key = String(values[i][schema.idempotency_key]);
      const item = byKey.get(key);
      if (!item || values[i][schema.status] !== 'PROCESSING' ||
          values[i][schema.claim_token] !== item.claimToken) continue;
      const remoteId = Object.prototype.hasOwnProperty.call(outcome.remoteIds, key)
        ? outcome.remoteIds[key]
        : '';
      const currentOperation = outboundOperation_(
        String(values[i][schema.row_id]).trim(),
        key,
        rowToObject_(schema, values[i]),
      );
      const currentHash = payloadHash_(currentOperation);
      const storedHash = String(values[i][schema.payload_hash]);
      if (storedHash !== item.payloadHash || currentHash !== item.payloadHash) {
        setControl_(controls, i - 1, 'status', 'RECONCILE');
        setControl_(controls, i - 1, 'http_status', outcome.httpStatus);
        setControl_(controls, i - 1, 'remote_id', safeCellText_(remoteId));
        setControl_(
          controls,
          i - 1,
          'error',
          'Payload changed after claim; reconcile the old operation before creating a new key.',
        );
        continue;
      }
      setControl_(controls, i - 1, 'status', outcome.status);
      setControl_(controls, i - 1, 'http_status', outcome.httpStatus);
      setControl_(controls, i - 1, 'remote_id', safeCellText_(remoteId));
      setControl_(controls, i - 1, 'error', safeCellText_(outcome.error));
    }
    writeControlBlock_(sheet, schema, controls);
    SpreadsheetApp.flush();
  } finally {
    lock.releaseLock();
  }
}

function requireSheet_() {
  const sheet = SpreadsheetApp.getActive().getSheetByName(APP.sheetName);
  if (!sheet) throw new Error(`Missing required tab: ${APP.sheetName}`);
  return sheet;
}

function requireSchema_(values) {
  if (values.length < 1) throw new Error('The outbound table has no header row.');
  const headers = values[0].map(value => String(value).trim());
  if (headers.some(header => !header)) throw new Error('Headers must not be blank.');
  if (new Set(headers).size !== headers.length) throw new Error('Headers must be unique.');
  const schema = Object.create(null);
  headers.forEach((header, index) => { schema[header] = index; });
  ['row_id', APP.requestHeader, ...APP.payloadHeaders, ...APP.controlHeaders]
    .forEach(header => {
      if (!(header in schema)) throw new Error(`Missing required header: ${header}`);
    });
  const controlStart = schema[APP.controlHeaders[0]];
  APP.controlHeaders.forEach((header, offset) => {
    if (schema[header] !== controlStart + offset) {
      throw new Error('Worker-owned control headers must be contiguous and in the documented order.');
    }
  });
  return schema;
}

function duplicateValues_(values, zeroBasedColumn) {
  const counts = new Map();
  values.slice(1).forEach(row => {
    const value = String(row[zeroBasedColumn]).trim();
    if (value) counts.set(value, (counts.get(value) || 0) + 1);
  });
  return new Set([...counts].filter(([, count]) => count > 1).map(([value]) => value));
}

function rowToObject_(schema, row) {
  return Object.fromEntries(APP.payloadHeaders
    .map(header => [header, jsonValue_(row[schema[header]])]));
}

function outboundOperation_(rowId, idempotencyKey, body) {
  return {row_id: rowId, idempotency_key: idempotencyKey, data: body};
}

function payloadHash_(operation) {
  const digest = Utilities.computeDigest(
    Utilities.DigestAlgorithm.SHA_256,
    JSON.stringify(operation),
    Utilities.Charset.UTF_8,
  );
  return Utilities.base64EncodeWebSafe(digest).replace(/=+$/, '');
}

function validateOutboundRow_(body, sheetRow) {
  if (typeof body.sku !== 'string' || !body.sku.trim() || body.sku.length > 100) {
    throw new Error(`Invalid sku at sheet row ${sheetRow}`);
  }
  if (!Number.isInteger(body.quantity) || body.quantity < 1 || body.quantity > 1000) {
    throw new Error(`Invalid quantity at sheet row ${sheetRow}`);
  }
  // Add application-specific authorization and cross-field invariants here.
}

function jsonValue_(value) {
  if (value instanceof Date) return value.toISOString();
  return value === '' ? null : value;
}

function readControlBlock_(values, schema) {
  return values.slice(1).map(row =>
    APP.controlHeaders.map(header => row[schema[header]]));
}

function setControl_(controls, zeroBasedDataRow, header, value) {
  controls[zeroBasedDataRow][APP.controlHeaders.indexOf(header)] = value;
}

function writeControlBlock_(sheet, schema, controls) {
  if (controls.length === 0) return;
  sheet.getRange(
    2,
    schema[APP.controlHeaders[0]] + 1,
    controls.length,
    APP.controlHeaders.length,
  ).setValues(controls);
}

function safeCellText_(value) {
  const text = String(value ?? '');
  return /^[=+\-@]/.test(text) ? `'${text}` : text;
}

function reconcileStaleClaims_() {
  // Implement the receiver's lookup-by-idempotency-key operation here.
  // For an expired PROCESSING lease: mark SENT only when the receiver proves
  // it committed; mark READY only when it proves it did not; otherwise leave
  // the row unchanged and alert an operator. Compare payload_hash before any
  // retry and create a new key if the payload changed. Never reset blindly.
  throw new Error('API-specific stale-claim reconciliation is not configured.');
}
```

The corresponding bound-project manifest can remain narrow:

```json
{
  "timeZone": "Etc/UTC",
  "exceptionLogging": "STACKDRIVER",
  "runtimeVersion": "V8",
  "oauthScopes": [
    "https://www.googleapis.com/auth/spreadsheets.currentonly",
    "https://www.googleapis.com/auth/script.external_request"
  ],
  "urlFetchWhitelist": [
    "https://api.example.com/v1/batches/"
  ]
}
```

For a standalone worker, replace `SpreadsheetApp.getActive()` with `SpreadsheetApp.openById()` using an explicit spreadsheet ID and replace both document locks with `LockService.getScriptLock()`. Use the full `https://www.googleapis.com/auth/spreadsheets` scope. If an installer function creates a time-driven trigger, add `https://www.googleapis.com/auth/script.scriptapp` and have its creator run the installer interactively once; if the trigger is installed manually, omit the installer code and that scope.

## Verify the integration

1. Use the Sheets skill to inspect the header/control range, formulas, protections, and a small sample before execution.
2. Send a non-sensitive test row to a test endpoint/environment with a unique idempotency key.
3. Confirm request shape on the receiving side without exposing the authorization header.
4. Inspect the Apps Script execution and sanitized log/error.
5. Re-inspect the Sheet to verify that only the intended control cells changed and no API response became a formula.
6. Test duplicate invocation, a `429`, a `5xx`, malformed JSON, a timeout, sorting while work is in flight, and overlapping workers before production use.

Official sources: [external APIs](https://developers.google.com/apps-script/guides/services/external), [`Range`](https://developers.google.com/apps-script/reference/spreadsheet/range), [`UrlFetchApp`](https://developers.google.com/apps-script/reference/url-fetch/url-fetch-app), [`HTTPResponse`](https://developers.google.com/apps-script/reference/url-fetch/http-response), [URL allowlists](https://developers.google.com/apps-script/manifest/allowlist-url), [menus](https://developers.google.com/apps-script/guides/menus), [custom functions](https://developers.google.com/apps-script/guides/sheets/functions), [best practices](https://developers.google.com/apps-script/guides/support/best-practices), [`PropertiesService`](https://developers.google.com/apps-script/reference/properties/properties-service), [`LockService`](https://developers.google.com/apps-script/reference/lock/lock-service), [`Utilities`](https://developers.google.com/apps-script/reference/utilities/utilities), [OAuth2 library](https://github.com/googleworkspace/apps-script-oauth2).
