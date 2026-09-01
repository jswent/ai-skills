# Applications, tasks, files, and notes

## Surface and dependencies

| Surface | Operations |
| --- | --- |
| `/api/applications/` | GET list, POST create |
| `/api/applications/{id}/` | GET, PATCH, DELETE |
| `/api/applications/{id}/stages/` | GET application stage history |
| `/api/applications/{id}/stages/{stage_id}/` | GET, PATCH stage record |
| `/api/applications/{id}/tasks/` | GET application tasks/responses |
| `/api/applications/{id}/tasks/{task_id}/` | GET, PATCH task responses/status |
| `.../tasks/{task_id}/files/` | POST upload |
| `.../files/{file_id}/` | GET download, DELETE |
| `/api/applications/{application_id}/notes/` | GET, POST, DELETE all notes |
| `.../notes/{id}/` | GET, PATCH, DELETE one note |

Before creating an application, resolve an existing applicant user, program, a stage belonging to that program, optional organization, and required application-target custom fields. Form responses are written to the application-task endpoint, not the application object.

The OpenAPI `Application` schema omits its path `id`; obtain the numeric ID from the live create/list response. Do not use `reference_id` as the path ID.

## Inspect and update

Start with the application, its stage records, and its tasks:

```text
smapply request GET /api/applications/123/
smapply request GET /api/applications/123/stages/
smapply request GET /api/applications/123/tasks/
```

For a task update, run `describe PATCH /api/applications/123/tasks/45/`. `ApplicationTaskPatch` includes status, completion timestamp, and `data`; the source models dynamic fields poorly, so derive exact question identifiers and value shapes from the task definition and live response. Apply does not document whether the nested `data` mapping is merged or replaced. Do not risk a single-key production update until that behavior is verified on the current tenant; the conservative fallback is a fresh GET followed by the complete intended mapping, preserving every untouched key.

Task status `3` means completed in the embedded enum, but the contract does not say whether setting it populates `completed_at` or whether callers should supply that timestamp. Do not invent one. Verify behavior on a disposable record or current tenant documentation, update once, then GET the task and confirm both fields.

Application-stage PATCH accepts a state and status ID. There is no documented endpoint enumerating all valid application status IDs. Reuse only an ID observed in trusted stage records or verified tenant configuration.

The optional prose-only `apply-automations: full` header can run stage/task events. It is a separate side effect: review what the tenant automation does, obtain authority, pass it deliberately, and verify the automation outcome separately.

## File workflow

1. GET the application task.
2. Confirm an upload task or a form field whose definition is a file field.
3. Review the current official endpoint prose. The OpenAPI says raw `application/octet-stream`, while the prose requires a logical field named `file` or a question identifier—an unresolved multipart-versus-raw ambiguity.
4. Do not guess the encoding in production. Live-test against a disposable record or use a verified tenant convention. The CLI supports both `--body-file --content-type application/octet-stream` and `--multipart-file file=PATH` (or `QUESTION_ID=PATH`).
5. Because upload can return an empty 201 response, GET the task again and resolve the new file ID, filename, and size.
6. Download with `--output`; verify size/hash and expected filename before treating it as complete.
7. Confirm the exact file ID before irreversible DELETE.

## Notes

Note creation accepts content and a private/admin-only flag. The `ApplicationNote` schema omits its ID, so resolve it from the live response/list before PATCH or DELETE. Collection DELETE removes every note on the application; treat that separately from deleting one note.

## Cascading deletion

Deleting an application also deletes form responses, uploaded files, recommendations, reviews, and assignments and cannot be restored. Before DELETE:

- GET the application and confirm numeric ID, title/reference, applicant, program, state, and organization;
- inspect tasks/files, notes, reviews, and assignments when their loss matters;
- name the cascade to the user and obtain explicit confirmation;
- execute once with `--confirm-mutation`;
- verify with a filtered collection and remember that 404 can also mean inaccessible.

## Official documentation

- [Applications list/create](https://smapply.io/api/documentation/#?route=get-/api/applications/)
- [Application tasks](https://smapply.io/api/documentation/#?route=get-/api/applications/{id}/tasks/)
- [Application notes](https://smapply.io/api/documentation/#?route=get-/api/applications/{application_id}/notes/)
