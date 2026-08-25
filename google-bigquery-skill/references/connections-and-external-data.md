# Connections and external data

Connections combine BigQuery metadata, a location, external IAM, and sometimes credentials. Enable the BigQuery Connection API only with authorization and create the connection in the same location as the BigQuery resources that use it.

## Inspect connections

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson \
  ls --connection

bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson \
  show --connection "${PROJECT_ID}.${BQ_LOCATION}.${CONNECTION_ID}"
```

Record type, location, service account, friendly name, description, and existing users. Connection type, ID, and location are effectively identity choices; plan recreation rather than assuming they can be edited.

## Cloud resource connections

Cloud resource connections do not require a user-supplied password and are the safest CLI-created connection type:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" mk --connection \
  --connection_type=CLOUD_RESOURCE \
  --display_name='Purpose of this connection' \
  "${CONNECTION_ID}"
```

Read the connection back and capture its generated service account. Grant that service account only the narrow external role needed, at the narrowest resource scope. For example, after explicit authorization:

```bash
gcloud storage buckets add-iam-policy-binding "gs://BUCKET" \
  --member="serviceAccount:${CONNECTION_SERVICE_ACCOUNT}" \
  --role='roles/storage.objectUser'
```

The required role differs by use case. Do not copy a broad role from an example without checking the target operation.

Update descriptive metadata only after inspection:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" update --connection \
  --description='Updated purpose' \
  "${CONNECTION_ID}"
```

Delete the exact connection only after checking dependent external tables, remote functions, remote models, and IAM bindings:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" rm --connection \
  "${CONNECTION_ID}"
```

## Connection IAM

Current `bq` releases can expose `--connection` on get/set/add/remove IAM policy commands. Check local help first, retrieve the current policy and `etag`, make one reviewed change, then verify:

```bash
bq help get-iam-policy
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson \
  get-iam-policy --connection "${PROJECT_ID}.${BQ_LOCATION}.${CONNECTION_ID}"
```

If the installed CLI does not fully support connection IAM, stop and record the need for the BigQuery Connection API or console. Do not confuse permission to use the connection with IAM granted to the connection's generated service account on an external resource; both sides may be required.

## Secret-bearing connections

Do not use `--connection_credential` for Cloud SQL or another username/password connection. Although `bq` exposes the flag, its JSON value is passed through the command line and can leak through process listings, shell history, logs, or transcripts. CLI-only v1 intentionally stops here and records a need for a secret-safe typed backend or another approved provisioning mechanism.

AWS and Azure connections also involve external identities and trust policies. Use the official workflow for the selected connection type and verify both clouds' policies; do not generalize the Cloud resource recipe.

## External tables

For a Cloud Storage BigLake/external table, create and inspect a definition before attaching it:

```bash
bq mkdef \
  --source_format=PARQUET \
  --connection_id="${PROJECT_ID}.${BQ_LOCATION}.${CONNECTION_ID}" \
  'gs://BUCKET/path/*.parquet' > table-definition.json

bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" mk --table \
  --external_table_definition=table-definition.json \
  "${PROJECT_ID}:${DATASET}.${TABLE}"
```

Review URIs, format, schema/autodetection, hive partition settings, metadata caching, connection, bucket location, and external IAM before creation. Verify the table definition, then dry-run a bounded query. External queries can report incomplete byte estimates and can incur charges in connected systems.

Official references: [BigQuery connections](https://cloud.google.com/bigquery/docs/working-with-connections), [Create a Cloud resource connection](https://cloud.google.com/bigquery/docs/create-cloud-resource-connection), [External tables](https://cloud.google.com/bigquery/docs/external-tables).
