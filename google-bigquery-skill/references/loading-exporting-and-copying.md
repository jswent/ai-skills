# Loading, exporting, and copying

Data movement can create substantial storage, query, network, and downstream effects. Resolve source, destination, format, location, schema behavior, and write disposition before running a job.

## Load data

Prefer Cloud Storage URIs for repeatable loads. For a self-describing Parquet source:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" load \
  --source_format=PARQUET \
  "${PROJECT_ID}:${DATASET}.${TABLE}" \
  'gs://BUCKET/path/*.parquet'
```

For CSV, make parsing and schema choices explicit:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" load \
  --source_format=CSV \
  --skip_leading_rows=1 \
  --field_delimiter=',' \
  "${PROJECT_ID}:${DATASET}.${TABLE}" \
  'gs://BUCKET/path/file.csv' \
  schema.json
```

With an existing destination, the default load behavior is append. State that explicitly in the change plan. `--replace=true` overwrites table data and requires separate authorization after inspecting the target. Use `--autodetect` only after sampling representative input and verifying the inferred result; a checked-in or reviewed JSON schema is safer for stable pipelines.

For evolving append schemas, use `--schema_update_option=ALLOW_FIELD_ADDITION` or `ALLOW_FIELD_RELAXATION` only after reviewing the exact incoming and destination schemas.

## Export data

Exports go to Cloud Storage and may require wildcard destinations for multiple files:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" extract \
  --destination_format=PARQUET \
  "${PROJECT_ID}:${DATASET}.${TABLE}" \
  'gs://BUCKET/exports/table-*.parquet'
```

Inspect the destination prefix and existing objects first. `bq extract` does not delete old objects at that prefix; stale shards can make a later read incorrect. Verify the job and list resulting objects with `gcloud storage ls`.

## Copy, clone, and snapshot

The copy command can overwrite an existing destination. Make `--no_clobber=true` the default:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" cp \
  --no_clobber=true \
  "${PROJECT_ID}:${SOURCE_DATASET}.${SOURCE_TABLE}" \
  "${PROJECT_ID}:${DEST_DATASET}.${DEST_TABLE}"
```

Create a clone or snapshot only after checking location and feature constraints:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" cp \
  --clone=true --no_clobber=true \
  "${PROJECT_ID}:${SOURCE_DATASET}.${SOURCE_TABLE}" \
  "${PROJECT_ID}:${DEST_DATASET}.${DEST_TABLE}"

bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" cp \
  --snapshot=true --no_clobber=true \
  "${PROJECT_ID}:${SOURCE_DATASET}.${SOURCE_TABLE}" \
  "${PROJECT_ID}:${DEST_DATASET}.${SNAPSHOT_TABLE}"
```

Do not use `--force` or omit `--no_clobber` unless overwrite is the user's explicit intent. Cross-region copies have different mechanisms and costs; a normal `bq cp` is not a universal migration command.

## Streaming inserts

`bq insert` is suitable for small manual tests, not a production ingestion design. It lacks the reliability, idempotency, throughput controls, and observability expected of a real streaming pipeline. If the task requires sustained streaming, record it as a CLI-only gap and recommend a supported ingestion service or client.

## Verify every data job

- Preserve and inspect the job ID, state, errors, input files, output rows, and bad-record counts.
- Read the destination table metadata and schema after completion.
- Compare expected and actual row counts with appropriate caveats.
- Do not retry an ambiguous load, copy, or export until checking whether the first job succeeded.

Official references: [Load data](https://cloud.google.com/bigquery/docs/loading-data), [Export table data](https://cloud.google.com/bigquery/docs/exporting-data), [Manage tables with bq](https://cloud.google.com/bigquery/docs/managing-tables).
