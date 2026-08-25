# IAM and governance

IAM changes are security-sensitive mutations. Inspect inheritance and the current policy, name the principal and role, explain the effective access, obtain explicit authorization, and verify afterward. Never grant broad primitive roles when a narrower predefined role works.

## Project IAM with gcloud

```bash
gcloud projects get-iam-policy "${PROJECT_ID}" --format=json
```

After authorization, add or remove one binding:

```bash
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member='user:USER_EMAIL' \
  --role='roles/bigquery.jobUser'

gcloud projects remove-iam-policy-binding "${PROJECT_ID}" \
  --member='user:USER_EMAIL' \
  --role='roles/bigquery.jobUser'
```

Read the policy again. Account for access inherited from folders and organizations. Treat `allUsers`, `allAuthenticatedUsers`, owners/admins, conditional bindings, and service-agent roles as high risk.

## Dataset access

For ordinary BigQuery roles on a dataset, prefer GoogleSQL DCL in a reviewed file:

```sql
GRANT `roles/bigquery.dataViewer`
ON SCHEMA `PROJECT_ID.DATASET`
TO "user:USER_EMAIL";
```

Execute it using the mutating SQL workflow and verify the dataset policy.

Recent `bq` versions expose `--dataset`, `--routine`, and `--connection` on IAM commands, but support has changed across releases. Check the installed version before relying on them:

```bash
bq version
bq help get-iam-policy
bq help set-iam-policy
```

For a supported resource type, preserve the `etag` by retrieving, editing, and replacing the policy:

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson get-iam-policy \
  --dataset "${PROJECT_ID}:${DATASET}" > current-policy.json

bq --project_id="${PROJECT_ID}" set-iam-policy \
  --dataset "${PROJECT_ID}:${DATASET}" proposed-policy.json
```

Do not drop the `etag`. Diff the complete files and verify afterward. If the installed CLI says the resource type is not fully supported, stop instead of assuming the flags work.

Authorized views, authorized datasets, and authorized routines use dataset access entries that are not interchangeable with ordinary role grants. For these cases, retrieve the full dataset representation, preserve every existing `access` entry and its `etag`, make one surgical change, and use the installed `bq update --source`/`--etag` syntax. Replacing the `access` array can revoke unrelated access, so never construct it from scratch.

## Table, view, routine, connection, and reservation IAM

For a simple supported binding, inspect before and after:

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson get-iam-policy \
  --table "${PROJECT_ID}:${DATASET}.${TABLE}"

bq --project_id="${PROJECT_ID}" add-iam-policy-binding \
  --table \
  --member='group:GROUP_EMAIL' \
  --role='roles/bigquery.dataViewer' \
  "${PROJECT_ID}:${DATASET}.${TABLE}"
```

Use the corresponding explicit type flag (`--routine`, `--connection`, or `--reservation`) only if present in local help. For complex or conditional policies, use the get/edit/set workflow with `etag` rather than an add/remove convenience command.

## Row-level and column-level controls

- Define row access policies with reviewed `CREATE ROW ACCESS POLICY`, `ALTER ROW ACCESS POLICY`, or `DROP ROW ACCESS POLICY` SQL. List them with `bq ls --row_access_policies` and inspect the target table.
- Manage policy-tag taxonomies with `gcloud data-catalog taxonomies ...`; inspect the taxonomy and IAM policy before any change.
- Attach policy tags through a full, reviewed table schema or supported DDL. Preserve all unrelated schema metadata.
- Data masking policies use the BigQuery Data Policy API/DDL surface and require separate IAM for masked access. Check current `gcloud`/`bq` help and official docs before use because availability and syntax can vary.

The general Data Catalog product was discontinued in 2026, but BigQuery policy tags were explicitly retained and the `gcloud data-catalog taxonomies` surface remains current for them. Do not use deprecated Data Catalog search or metadata commands as a general catalog backend; use the current BigQuery/Knowledge Catalog guidance for those tasks.

Governance operations often span BigQuery, Data Catalog, IAM, and Data Policy APIs. If the two CLIs cannot express the necessary transaction safely, record that as a gap for a future typed backend rather than applying partial security state.

Official references: [Control access to BigQuery resources](https://cloud.google.com/bigquery/docs/control-access-to-resources-iam), [Authorized views](https://cloud.google.com/bigquery/docs/authorized-views), [Row-level security](https://cloud.google.com/bigquery/docs/row-level-security-intro), [Column-level access control](https://cloud.google.com/bigquery/docs/column-level-security-intro).
