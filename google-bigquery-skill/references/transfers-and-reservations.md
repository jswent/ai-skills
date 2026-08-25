# Transfers, scheduled queries, and reservations

These resources create future work or paid capacity. Listing and inspection are read-only; creation, update, manual runs, assignments, and deletion require explicit authorization.

## Transfer configurations and scheduled queries

Check the BigQuery Data Transfer API and inspect existing configurations in the exact location:

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson ls \
  --transfer_config --transfer_location="${BQ_LOCATION}"
```

Show an exact configuration using the resource name returned by `ls`:

```bash
bq --project_id="${PROJECT_ID}" --format=prettyjson show \
  --transfer_config \
  "projects/${PROJECT_ID}/locations/${BQ_LOCATION}/transferConfigs/${TRANSFER_CONFIG_ID}"
```

Create transfers with `bq mk --transfer_config`. Required flags differ by data source, and many sources need a user authorization flow that an agent must not automate. Before creation:

1. Run `bq help mk` and use the source's official guide.
2. Review source, destination dataset, location, schedule, start/end time, parameters, service account, notification settings, encryption key, and backfill behavior.
3. Explain future query/transfer costs and the identity that will run the transfer.
4. Obtain authorization, create once, then show the resulting config.

For a scheduled query, keep SQL in a reviewed file and prefer a service account. The CLI can create scheduled queries through `bq query --schedule=...` or `bq mk --transfer_config --data_source=scheduled_query`; inspect `bq help query` and `bq help mk` for the installed-version flags. Never interpolate secrets into transfer parameters or SQL.

Update only named fields with `bq update --transfer_config`. Before deleting, inspect recent runs and downstream expectations:

```bash
bq --project_id="${PROJECT_ID}" rm --transfer_config \
  "projects/${PROJECT_ID}/locations/${BQ_LOCATION}/transferConfigs/${TRANSFER_CONFIG_ID}"
```

Do not use `--force` as a substitute for confirmation.

## Reservations, assignments, and commitments

Inventory the capacity state first:

```bash
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson \
  ls --reservation
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson \
  ls --reservation_assignment
bq --project_id="${PROJECT_ID}" --location="${BQ_LOCATION}" --format=prettyjson \
  ls --capacity_commitment
```

Use `bq show` with the corresponding type flag and exact identifier for detail. Also inspect reservation IAM when changing who can use capacity.

Before `bq mk`, `bq update`, or `bq rm` for these resources, require explicit approval that acknowledges:

- Admin project, location, edition, baseline slots, autoscaling limit, and assignment scope.
- Current pricing/billing implications.
- Commitment plan, renewal plan, term, and whether cancellation is allowed.
- Workloads moved by an assignment and the effect of deleting or reassigning it.

Capacity commitments can create material, long-lived financial obligations. Never purchase, renew, merge, split, or change a commitment based only on a technical request such as "make queries faster." Use the current `bq help mk`, `bq help update`, and `bq help rm` syntax only after the commercial choice is explicit.

## Verification

- Read back the resource and IAM policy.
- For transfers, inspect the next run time, recent runs, logs, and destination output.
- For reservations, verify assignments and effective capacity from the intended project/location.
- If a command times out, inspect before retrying; duplicate transfer configs or capacity operations can have real cost.

Official references: [BigQuery Data Transfer Service](https://cloud.google.com/bigquery/docs/dts-introduction), [Schedule queries](https://cloud.google.com/bigquery/docs/scheduling-queries), [Introduction to reservations](https://cloud.google.com/bigquery/docs/reservations-intro), [Workload commitments](https://cloud.google.com/bigquery/docs/reservations-commitments).
