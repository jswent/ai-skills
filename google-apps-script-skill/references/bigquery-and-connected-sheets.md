# BigQuery and Connected Sheets integration

Keep Connected Sheets automation and direct BigQuery jobs distinct. The Apps Script skill coordinates the integration; `google-bigquery-skill` owns query/resource/cost/IAM operations, and `google-sheets-skill` verifies the workbook.

## Choose the pathway

Use **Connected Sheets automation** when the workbook should retain a BigQuery data source, extract, pivot, chart, formula, or refresh workflow that Sheet users can analyze. Apps Script uses the Spreadsheet service after calling:

```javascript
SpreadsheetApp.enableBigQueryExecution();
```

This requires `https://www.googleapis.com/auth/bigquery.readonly` in addition to the appropriate spreadsheet scope. Creating or refreshing data-source objects is asynchronous; wait for completion with a bounded timeout and inspect the execution status/error before reading results.

Use the **BigQuery advanced service** when Apps Script itself must submit a direct BigQuery job or inspect BigQuery resources. Enable `BigQuery` in `dependencies.enabledAdvancedServices`; with a standard Cloud project, also enable the BigQuery API in that Cloud project. The service is a thin wrapper over the public BigQuery API, so SQL, billing, IAM, location, and job-safety requirements still apply.

Use the **BigQuery skill directly** when the task is principally SQL, schema/resource management, loading/export, IAM, scheduled work, or cost control. Apps Script is not a substitute for `bq` dry runs, parameterization, byte ceilings, explicit location, and job verification.

## Connected Sheets execution model

Connected Sheets availability depends on the Workspace edition/admin configuration. The effective Apps Script user must also have the BigQuery permissions needed for the billing project and referenced data; spreadsheet access alone is not BigQuery authorization.

The data-source spec names a billing project. That project is charged for query processing. Resolve and review it explicitly—never infer it from the Sheet URL or ambient `gcloud` default.

Typical Apps Script sequence:

```javascript
function refreshBigQueryData() {
  SpreadsheetApp.enableBigQueryExecution();
  const spreadsheet = SpreadsheetApp.getActive();
  const dataSheet = spreadsheet.getSheetByName('Data Sheet 1');
  if (!dataSheet) throw new Error('Data source sheet not found.');
  const table = dataSheet.getDataSourceTables()[0];
  if (!table) throw new Error('No data source table found.');

  table.refreshData();
  const status = table.waitForCompletion(300);
  if (status.getExecutionState() === SpreadsheetApp.DataExecutionState.ERROR) {
    throw new Error(`Connected Sheets refresh failed: ${status.getErrorCode()}`);
  }
}
```

Inspect current class/method help before adapting this sketch; tables, pivots, formulas, charts, and data-source sheets expose their own refresh/wait/status methods. `waitForCompletion()` has a maximum 300-second wait and throws on timeout without cancelling the execution. Do not repeatedly submit refreshes after an ambiguous timeout.

## Cross-skill workflow

1. With the Sheets skill, inspect workbook data sources, target tabs/ranges, formulas, pivots, protections, and existing refresh state.
2. With the BigQuery skill, resolve the signed-in identity, billing/data projects, location, IAM, query text, dry-run bytes, and a deliberate maximum-bytes-billed ceiling.
3. With this skill, review Apps Script source, `bigquery.readonly` or advanced-service scopes, trigger identity, manifest dependencies, and asynchronous wait/error handling.
4. Obtain separate authority for Apps Script push, trigger installation, Cloud API enablement, BigQuery jobs/data changes, or scheduled refreshes.
5. Execute once and inspect the Apps Script/BigQuery job state rather than blindly retrying.
6. Use the Sheets skill to verify the final data source, extract, formulas, and displayed values.

For direct BigQuery advanced-service code, route every query through the BigQuery skill's safeguards: GoogleSQL, parameters for values, dry run, explicit location, bounded output, cost ceiling, and job read-back. Do not embed service-account keys or connection credentials in Apps Script properties or source.

## Trigger and access caveats

- An installable/time-driven refresh runs as the trigger creator and consumes that account's Apps Script/BigQuery authorization and quotas.
- A Sheets-only collaborator may view existing Connected Sheets results but cannot necessarily refresh them; BigQuery IAM remains authoritative.
- API/Apps Script writes do not fire edit triggers, so a Sheets agent cannot initiate a refresh merely by writing a control cell unless a time-driven worker polls it.
- Moving to a standard Cloud project or enabling BigQuery APIs/services changes authorization and may require users to consent again.
- Scheduled work and billing-project changes are ongoing cost/authority decisions, not routine source edits.

Official sources: [Connected Sheets with Apps Script](https://developers.google.com/apps-script/guides/sheets/connected-sheets), [`enableBigQueryExecution`](https://developers.google.com/apps-script/reference/spreadsheet/spreadsheet-app#enablebigqueryexecution), [BigQuery advanced service](https://developers.google.com/apps-script/advanced/bigquery), [advanced services](https://developers.google.com/apps-script/guides/services/advanced), [Connected Sheets with the Sheets API](https://developers.google.com/workspace/sheets/api/guides/connected-sheets), [BigQuery Connected Sheets](https://cloud.google.com/bigquery/docs/connected-sheets), [running BigQuery queries](https://cloud.google.com/bigquery/docs/running-queries).
