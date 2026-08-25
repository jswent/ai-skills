# Datasets, tables, and schemas

## Inspect first

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson ls --datasets
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  show --dataset "${PROJECT_ID}:${DATASET}"
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  ls "${PROJECT_ID}:${DATASET}"
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  show "${PROJECT_ID}:${DATASET}.${TABLE}"
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  show --schema "${PROJECT_ID}:${DATASET}.${TABLE}"
```

Capture location, labels, expiration defaults, encryption, partitioning, clustering, schema, and resource `etag` where relevant.

## Datasets

Create only after the location and governance settings are explicit:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" mk --dataset \
  --description='Purpose of this dataset' \
  --label='environment:development' \
  "${PROJECT_ID}:${DATASET}"
```

Update one property at a time when possible:

```bash
bq --project_id="${PROJECT_ID}" update --dataset \
  --description='Updated purpose' \
  "${PROJECT_ID}:${DATASET}"
```

Dataset location is immutable. Default expirations affect newly created resources and can delete data later; explain the units and resulting timestamp before setting them.

Delete only after listing contents and receiving exact confirmation:

```bash
bq --project_id="${PROJECT_ID}" rm --dataset "${PROJECT_ID}:${DATASET}"
```

Never add `--recursive` or `--force` merely to bypass a prompt. A non-empty dataset deletion needs separate confirmation that names the dataset and acknowledges all contained resources.

## Tables

Use a JSON schema for nested fields, modes, descriptions, policy tags, precision, and defaults:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" mk --table \
  --description='Purpose of this table' \
  "${PROJECT_ID}:${DATASET}.${TABLE}" schema.json
```

For time partitioning, clustering, expiration, encryption, and labels, inspect `bq help mk` and make the settings explicit. Do not add them from an assumed house default.

## Safe schema changes

1. Export and retain the current full schema:

   ```bash
   bq --project_id="${PROJECT_ID}" --format=prettyjson show --schema \
     "${PROJECT_ID}:${DATASET}.${TABLE}" > current-schema.json
   ```

2. Create a proposed full JSON schema that preserves every existing field and order. New fields added with `bq update` must follow BigQuery's allowed evolution rules; use `NULLABLE` or `REPEATED` unless a backfill plan makes a stricter change valid. Add nested fields at the end of their containing `fields` array.
3. Diff `current-schema.json` and the proposal. Explain loss, compatibility, and downstream-query risks.
4. Apply only after authorization:

   ```bash
   bq --project_id="${PROJECT_ID}" update \
     "${PROJECT_ID}:${DATASET}.${TABLE}" proposed-schema.json
   ```

5. Read the schema back and compare it with the proposal.

Do not use inline schemas for an existing complex table: inline definitions cannot safely preserve every mode, description, and nested field. `bq update` supports additive/relaxing changes, not every transformation. Use reviewed GoogleSQL DDL for supported renames, drops, type changes, defaults, and table options. For destructive or rewrite-requiring changes, create a replacement table, validate it, and plan a controlled cutover rather than forcing an in-place edit.

## Verification

After creation or update, re-run `bq show` and verify:

- Fully qualified resource name and location.
- Schema, partitioning, clustering, labels, expiration, and encryption.
- Row count or storage metadata only as context; metadata can lag.
- Any downstream view, routine, or load-job assumptions affected by the change.

Official references: [Manage datasets](https://cloud.google.com/bigquery/docs/datasets), [Specify schemas](https://cloud.google.com/bigquery/docs/schemas), [Modify table schemas](https://cloud.google.com/bigquery/docs/managing-table-schemas).
