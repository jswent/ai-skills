# Programs, workflow definitions, and custom fields

## Surface

| Surface | Operations |
| --- | --- |
| `/api/programs/` | GET, POST |
| `/api/programs/{id}/` | GET, PATCH, DELETE |
| `/api/stages/`, `/api/stages/{id}/` | GET only |
| `/api/tasks/`, `/api/tasks/{id}/` | GET only |
| `/api/customfields/` | GET, POST |
| `/api/customfields/{id}/` | GET, PATCH, DELETE |

Resolve workflow IDs in order: program → stages → tasks → form question identifiers. A program ID, stage ID, task ID, and question identifier are different namespaces.

## Programs

The documentation requires `name` and `listing_url` for program creation and says creation also makes an initial applicant stage. The OpenAPI's required/response schemas are inconsistent, so inspect the live create response and re-read the new program by numeric ID.

Program source fields and workflow shape can affect active applications. For PATCH, GET first and send only intended fields; do not submit the broad output schema wholesale.

The live `/api/programs/` collection filters program names with the `name` query parameter, although the current OpenAPI operation declares no query parameters. Do not use the application collection's `title` filter here. After any narrow collection query, verify that the returned `filters_applied` contains the intended key and value before trusting the result scope; an ignored filter can silently return every accessible program.

Deleting a program irreversibly deletes its stages, applications, recommendations, reviews, and awards. Enumerate those dependent records and obtain explicit cascade confirmation before the single DELETE attempt.

## Stages and tasks

Use program-filtered stage queries and stage-filtered task queries. Documented stage types include applicant, simple review, advanced review, holding, and review group stages. Task definitions can be form or ranking tasks, even though the detail schema currently understates this union.

Form task definitions expose field identifiers, names, choices, required flags, validations, and field types. In live responses, `fields` can be an object keyed by opaque field IDs rather than the array-like shape implied by parts of the contract, and a field's `identifier` can be null. Preserve the mapping keys, inspect each live field object, and use only a confirmed non-null response identifier accepted by the corresponding application task. Never invent question identifiers or infer them from labels.

The API exposes stage/task definitions as read-only. Do not imply that the generic request wrapper can mutate a surface whose current documentation has no write operation.

## Custom fields

Filter custom fields by target before using IDs. Documented targets include applicant, application, decision, organization, program, recommender, and reviewer. The field's target and type cannot be changed after creation.

Before creating a user, application, organization, or program, list required custom fields for that target and build `{id, value}` pairs using live IDs and compatible values. Labels/names are not IDs.

Deleting a custom field deletes all associated data. Before DELETE, resolve the exact field, target, type, and usage; name the data-loss scope; obtain explicit confirmation; execute once; and verify the field list plus affected records.

## Official documentation

- [Programs](https://smapply.io/api/documentation/#?route=get-/api/programs/)
- [Stages](https://smapply.io/api/documentation/#?route=get-/api/stages/)
- [Tasks](https://smapply.io/api/documentation/#?route=get-/api/tasks/)
- [Custom fields](https://smapply.io/api/documentation/#?route=get-/api/customfields/)
