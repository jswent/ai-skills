# Reports, activity, and API logging

## Report surface

| Method/path | Purpose |
| --- | --- |
| `GET/POST /api/reports/` | list/create report definitions |
| `GET/PATCH/DELETE /api/reports/{id}/` | manage one definition |
| `POST /api/reportsjobs/` | start generation |
| `DELETE /api/reportsjobs/{id}/` | cancel generation for report ID |
| `GET /api/reportsstatuses/` | poll statuses |
| `GET/DELETE /api/reports/{id}/download/` | download/delete generated artifact |

Report sources are documented as applications, reviews, recommendations, or users. Program is required for the first three and must be absent for a user report. Source and program are immutable; report names must be unique.

## Generation lifecycle

1. `describe` the relevant report operations and inspect the `ReportColumns`, `ReportFilter`, and related schemas.
2. Resolve dynamic column tokens from trusted program/task/custom-field configuration. Do not hand-invent question/custom-field identifiers.
3. Create or inspect the definition and retain its numeric `Report.id`.
4. POST `{ "id": REPORT_ID, "format": "csv" | "excel" }` to `/api/reportsjobs/` with mutation confirmation.
5. If Apply returns 409, inspect status rather than retrying; the report may already be queued or generating.
6. Poll `/api/reportsstatuses/?id=REPORT_ID` until generated, error, or canceled. Report progress using returned row/total values when present.
7. Download only after generated status using `--output`; verify filename, size, hash, and expected format.
8. Deleting `/download/` removes the generated artifact, not the report definition. Cancel and delete use the numeric report ID, not `Report.job_id`.

Do not automatically poll indefinitely. Use bounded intervals outside the CLI and surface errors/warnings. Report downloads can contain large amounts of personal or review data; use a narrow definition and protected output path.

## Activity versus API log

`/api/activity/` is the business activity stream. It can filter by actor, application, category, timestamp, organization, and program. Visibility follows caller permissions.

`/api/log/` is the Apply Connect request log and can filter by actor, object/parent ID, role, status, timestamp, and URL. Its OpenAPI response is mistakenly modeled as one object despite list semantics.

Use the log to diagnose or corroborate an API call, but not as proof that downstream email, automation, report processing, or another business workflow finished. Combine it with the resource/status endpoint.

## Deletion

- Report definition DELETE removes the definition; inspect active/generated state and consumers first.
- Download DELETE removes only the current generated file.
- Report-job DELETE cancels generation and can race with completion; re-read status.

Each needs separate authorization and verification.

## Official documentation

- [Reports](https://smapply.io/api/documentation/#?route=get-/api/reports/)
- [Report generation jobs](https://smapply.io/api/documentation/#?route=post-/api/reportsjobs/)
- [Report statuses](https://smapply.io/api/documentation/#?route=get-/api/reportsstatuses/)
- [Activity](https://smapply.io/api/documentation/#?route=get-/api/activity/)
- [API log](https://smapply.io/api/documentation/#?route=get-/api/log/)
