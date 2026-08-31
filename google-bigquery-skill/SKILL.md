---
name: google-bigquery-skill
description: Use when querying, inspecting, creating, updating, loading, exporting, or administering Google BigQuery with the bq and gcloud CLIs, including datasets, tables, schemas, views, routines, models, jobs, IAM, connections, transfers, and reservations.
allowed-tools: Bash, Read
---

# Google BigQuery CLI skill

Operate BigQuery with the Google Cloud SDK only:

- Use `bq` for BigQuery resources, SQL, jobs, data movement, transfers, and reservations.
- Use `gcloud` for authentication, project/API configuration, surrounding Google Cloud IAM, Cloud Storage, and Data Catalog policy tags.
- Prefer JSON output so results can be inspected reliably. Do not add a Python wrapper or a second credential store for ordinary work.

Use `google-apps-script-skill` when BigQuery or Connected Sheets is being invoked from Apps Script source, a Sheet menu, or a trigger. Keep SQL, dry runs, bytes billed, jobs, datasets, IAM, and billing-project decisions in this skill; use `google-sheets-skill` to verify the resulting workbook/data-source state.

## Route the task

Read only the references needed for the request:

| Task | Reference |
| --- | --- |
| Install, authenticate, select project/location, enable APIs | [setup-and-context.md](references/setup-and-context.md) |
| Query, dry run, parameters, results, jobs | [querying-and-jobs.md](references/querying-and-jobs.md) |
| Datasets, tables, schemas, labels, expiration | [datasets-tables-and-schemas.md](references/datasets-tables-and-schemas.md) |
| Load, export, copy, clone, snapshot | [loading-exporting-and-copying.md](references/loading-exporting-and-copying.md) |
| Views, materialized views, routines, procedures, models | [views-routines-and-models.md](references/views-routines-and-models.md) |
| Project/resource IAM, dataset access, row/column controls | [iam-and-governance.md](references/iam-and-governance.md) |
| Connections and external data | [connections-and-external-data.md](references/connections-and-external-data.md) |
| Scheduled transfers, reservations, commitments | [transfers-and-reservations.md](references/transfers-and-reservations.md) |

## Non-negotiable workflow

1. Resolve the active identity, explicit project ID, and BigQuery location before acting. Do not silently rely on ambient defaults.
2. Inspect an existing resource before changing it. For IAM or schema replacement, retain the current `etag` and the full unchanged policy/schema.
3. Explain the exact mutation, target, expected effect, and important cost or access impact.
4. Obtain explicit user authorization for deletions, overwrites, recursive operations, IAM changes, data writes, scheduled work, and capacity purchases or commitments.
5. Make the narrowest change. Never blind-retry a mutation after a timeout or ambiguous response; inspect the resource or job first.
6. Read the resource or job back and verify the intended state. Report identifiers, location, and relevant job statistics.

## Query and cost safety

- Always use GoogleSQL: `--use_legacy_sql=false`.
- Dry-run analytical queries before execution. Report the byte estimate, then set a deliberate `--maximum_bytes_billed` ceiling on the real query.
- Bound displayed results with `--max_rows`; use `bq head` for a simple table preview.
- Parameterize values with `--parameter`; parameters cannot replace identifiers such as table names.
- A `LIMIT` clause usually limits returned rows, not bytes scanned. Use partition filters, selected columns, and clustered filters to reduce work.
- Treat DML, DDL, destination tables, scheduled queries, and scripts as mutations even when invoked through `bq query`.

## Credential and secret safety

- Never put passwords, private keys, access tokens, or service-account key JSON in command arguments, SQL, logs, or skill files.
- Do not use `bq ... --connection_credential=...`; credentials in process arguments and shell history are not an acceptable secret path.
- Prefer user login or service-account impersonation. Do not create or download a service-account key unless the user explicitly requires it and accepts the risk.
- Browser-based login is user-driven. Do not attempt to capture or relay verification codes.

## CLI compatibility and boundaries

The `bq` CLI evolves independently of this skill. Before using an unfamiliar or version-sensitive resource flag, run `bq version` and `bq help COMMAND`; for `gcloud`, run the relevant `--help`. If the installed CLI lacks a required operation, stop and identify the missing API/client-library capability instead of substituting unreviewed REST calls.

CLI-only coverage is broad but not absolute. Secret-bearing connections are intentionally excluded by the safety rule above. Complex multi-resource deployments, repeatable infrastructure promotion, and large policy/schema transformations may be better served later by Terraform or a typed client. Record such gaps during manual testing rather than weakening the safeguards.
