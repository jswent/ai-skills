# Setup and execution context

Use this reference before the first BigQuery operation in a task or whenever identity, project, or location is ambiguous.

## Check the tools and identity

```bash
command -v gcloud
command -v bq
gcloud version
bq version
gcloud auth list --filter=status:ACTIVE --format=json
gcloud config list --format=json
```

Do not treat the configured project as authorization to mutate it. Record these values explicitly for the task:

```bash
PROJECT_ID="verified-project-id"
BQ_LOCATION="verified-location"
```

Use `${PROJECT_ID}` and `${BQ_LOCATION}` on subsequent commands. A dataset's location cannot be changed after creation, and jobs that reference regional resources must run in a compatible location.

## Authentication

For a user's interactive account, the user runs:

```bash
gcloud auth login
```

`bq` uses credentials managed by the Google Cloud CLI. Do not run a separate Application Default Credentials login merely for `bq`.

Prefer service-account impersonation over key files. Because `bq` inherits the Google Cloud CLI configuration, use a dedicated named configuration if persistent impersonation is required:

```bash
gcloud config configurations create bigquery-agent
gcloud config set project "${PROJECT_ID}"
gcloud config set auth/impersonate_service_account "SERVICE_ACCOUNT_EMAIL"
```

Creating or changing a persistent configuration requires user authorization. Verify the impersonated principal and later unset it or switch configurations when the task ends:

```bash
gcloud config unset auth/impersonate_service_account
```

For surrounding `gcloud` commands, per-command `--impersonate-service-account=SERVICE_ACCOUNT_EMAIL` avoids persistent state. Never activate a service account from a downloaded key unless explicitly required.

## Check and enable APIs

Read-only check:

```bash
gcloud services list --enabled --project="${PROJECT_ID}" \
  --filter='config.name:bigquery.googleapis.com' --format=json
```

Enable only APIs required by the requested work and only with authorization:

```bash
gcloud services enable bigquery.googleapis.com --project="${PROJECT_ID}"
gcloud services enable bigqueryconnection.googleapis.com --project="${PROJECT_ID}"
gcloud services enable bigquerydatatransfer.googleapis.com --project="${PROJECT_ID}"
gcloud services enable bigqueryreservation.googleapis.com --project="${PROJECT_ID}"
gcloud services enable datacatalog.googleapis.com --project="${PROJECT_ID}"
gcloud services enable bigquerydatapolicy.googleapis.com --project="${PROJECT_ID}"
```

Do not enable every API by default. Service Usage changes are project mutations and require `serviceusage.services.enable`.

## Establish resource context

Inspect the project and datasets without mutation:

```bash
gcloud projects describe "${PROJECT_ID}" --format=json
bq --project_id="${PROJECT_ID}" --format=prettyjson ls --datasets
```

For an existing dataset, verify the location before submitting a job:

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson \
  show --dataset "${PROJECT_ID}:${DATASET}"
```

If the request omits a location for a new dataset, stop for a choice: location affects colocation, availability, data residency, and cannot be edited later.

## Troubleshooting

- Use `bq --format=prettyjson show ...` to retain structured error details.
- Use `bq help COMMAND` and the relevant `gcloud ... --help` for installed-version syntax.
- Avoid `--apilog=stdout` around credentials or sensitive SQL; API logs can expose request details.
- Do not mutate the user's default project or global CLI configuration merely for convenience.

Official references: [bq CLI reference](https://cloud.google.com/bigquery/docs/reference/bq-cli-reference), [Google Cloud CLI authentication](https://cloud.google.com/sdk/docs/authorizing).
