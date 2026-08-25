# Views, routines, and models

Use reviewed GoogleSQL files for definitions. `bq` remains the execution and inspection backend.

## Views and materialized views

Inspect an existing view before replacement:

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  show "${PROJECT_ID}:${DATASET}.${VIEW}"
```

Prefer DDL in a `.sql` file, for example `CREATE VIEW`, `CREATE OR REPLACE VIEW`, or `CREATE MATERIALIZED VIEW`, then use the query workflow:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" query \
  --use_legacy_sql=false --dry_run=true < view.sql

bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson query \
  --use_legacy_sql=false < view.sql
```

The second command is a mutation and requires authorization. Before replacement, compare the existing and proposed SQL, output schema, security mode, labels, expiration, and authorized-view dependencies. Dry-run behavior for DDL is limited; verify by reading the view back and, when safe, dry-running a bounded query against it.

## Routines and stored procedures

List and inspect routines:

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  ls --routines "${PROJECT_ID}:${DATASET}"
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  show --routine "${PROJECT_ID}:${DATASET}.${ROUTINE}"
```

Create functions, table functions, and procedures with reviewed `CREATE FUNCTION`, `CREATE TABLE FUNCTION`, or `CREATE PROCEDURE` SQL. Treat remote functions and procedure calls as higher risk because they can invoke external systems or contain side effects.

Delete only after inspecting dependencies and confirming the exact routine:

```bash
bq --project_id="${PROJECT_ID}" rm --routine \
  "${PROJECT_ID}:${DATASET}.${ROUTINE}"
```

## BigQuery ML models

Use `CREATE MODEL` or `CREATE OR REPLACE MODEL` through the same SQL-file workflow. Training can incur large query and service costs, and remote models can call other Google Cloud services. Inspect training data, location, connection, options, and dry-run estimate before authorization.

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  ls --models "${PROJECT_ID}:${DATASET}"
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  show --model "${PROJECT_ID}:${DATASET}.${MODEL}"
```

Delete only after checking dependent queries and endpoints:

```bash
bq --project_id="${PROJECT_ID}" rm --model \
  "${PROJECT_ID}:${DATASET}.${MODEL}"
```

## Verification

- Read back the canonical definition and metadata.
- Compare the output schema or routine signature with the intended contract.
- Preserve the creation job and surface warnings.
- For views, dry-run representative consuming queries.
- For models, inspect training/evaluation metadata; do not infer model quality from job success alone.

Official references: [Create views](https://cloud.google.com/bigquery/docs/views), [User-defined functions](https://cloud.google.com/bigquery/docs/user-defined-functions), [Stored procedures](https://cloud.google.com/bigquery/docs/procedures), [BigQuery ML introduction](https://cloud.google.com/bigquery/docs/bqml-introduction).
