# Querying and jobs

## Preview without a query job

Use `bq head` for a bounded table sample. It does not scan the table through a query job:

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson head \
  --max_rows=20 --selected_fields='column_a,column_b' \
  "${PROJECT_ID}:${DATASET}.${TABLE}"
```

Do not present a sample as complete or statistically representative.

## Query from a SQL file

Prefer a reviewed `.sql` file over fragile shell quoting. Always force GoogleSQL.

Dry run first:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" query \
  --use_legacy_sql=false --dry_run=true < query.sql
```

Report the estimated bytes. Estimates can be conservative for clustered tables and can be zero or unavailable for some external or multi-statement queries.

Run only after selecting a deliberate billing ceiling:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson query \
  --use_legacy_sql=false \
  --maximum_bytes_billed="${MAX_BYTES}" \
  --max_rows=200 \
  --job_timeout_ms=600000 \
  < query.sql
```

`--job_timeout_ms` is a server-side attempt to stop a long job, not a guaranteed client deadline. If the client loses the response, find the job before retrying.

## Query parameters

Parameterize values rather than interpolating them into SQL:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson query \
  --use_legacy_sql=false \
  --parameter='start_date:DATE:2026-01-01' \
  --parameter='status:STRING:active' \
  --maximum_bytes_billed="${MAX_BYTES}" \
  --max_rows=200 \
  < query.sql
```

In SQL, reference named parameters as `@start_date` and `@status`. Parameters cannot substitute project, dataset, table, column, or other identifiers. Validate dynamic identifiers against an allowlist before constructing SQL.

Command arguments are visible to local process inspection and may enter shell history, so do not use query parameters to transmit secrets. For complex arrays or structs, use the CLI's JSON parameter-file form after inspecting `bq help query`.

## Mutating SQL

Treat all of the following as mutations requiring an explicit preview and authorization:

- `INSERT`, `UPDATE`, `DELETE`, `MERGE`, and `TRUNCATE`.
- `CREATE`, `ALTER`, `DROP`, `GRANT`, and `REVOKE`.
- Queries using `--destination_table`, `--append_table`, or `--replace`.
- Multi-statement scripts, scheduled queries, and stored procedure calls with side effects.

Dry-run support and byte estimates vary for DDL and scripts. Inspect affected resources both before and after execution. Preserve the job ID and report affected row counts or DDL target metadata from the job response.

## Inspect and cancel jobs

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson ls \
  --jobs --max_results=50 "${PROJECT_ID}"

bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson \
  show --job "${PROJECT_ID}:${JOB_ID}"
```

Cancel only the exact verified job:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" \
  cancel "${PROJECT_ID}:${JOB_ID}"
```

Cancellation is best-effort. Read the job again and distinguish `DONE` with an error from successful completion.

## Cost interpretation

- `LIMIT` normally reduces returned rows, not bytes read from non-clustered tables.
- Avoid `SELECT *`; select needed columns and filter partitions.
- Query cache hits can bill zero bytes, but do not assume a future run will hit cache.
- `--maximum_bytes_billed` caps analysis bytes, not every possible charge such as storage, transfers, services reached through connections, or reserved capacity.

Official references: [Run queries with the bq tool](https://cloud.google.com/bigquery/docs/running-queries), [Estimate and control query costs](https://cloud.google.com/bigquery/docs/best-practices-costs).
