# Schemas and OpenAPI discovery

## Use the embedded contract

The shipped CLI embeds a normalized snapshot of `https://smapply.io/api/openapi.yaml`. It is available offline:

```text
smapply spec-info
smapply tags
smapply operations --tag Organizations
smapply operations --method DELETE
smapply describe POST /api/applications/
smapply schemas --search Eligibility
smapply schema ApplicationPost --resolve-depth 2
```

`spec-info` reports retrieval time, OpenAPI/API versions, operation/schema counts, source URL, and raw SHA-256. Use that provenance when upstream behavior appears newer than the embedded snapshot.

## Why schemas are advisory

The current source is useful for endpoint discovery but unsafe as a strict generated SDK contract:

- all 107 operations lack `operationId`;
- declared Bearer/Cookie security schemes are not attached globally or per operation;
- documented paginated envelopes and `per_page` are absent;
- most object-like schemas omit `type: object` and required fields;
- standard error bodies have descriptions but no schemas;
- many dynamic mappings are modeled as literal placeholder properties;
- blank/null variants mentioned in prose are not represented.

Confirmed examples include essential `id` fields missing from Application, Program, and ApplicationNote; application `title` filter typed as integer; user `email` filter formatted as a date-time; Organization requiring an undefined `name` property; and report predicate enums parsed inconsistently by YAML tooling.

Consequences:

1. Preserve unknown response fields and do not reject additive changes.
2. Validate task-specific invariants manually, especially IDs, required creation inputs, dynamic question/custom-field keys, and enum meanings.
3. Prefer a live GET or filtered list over assuming the declared response shape.
4. Use `--allow-unknown-operation` only after reviewing current official documentation and tenant behavior.

`request --dry-run` performs conservative runtime checks for declared JSON object/array/scalar types, enums, required fields, and a small manually verified overlay. It does not validate query types or prove that the server accepts a payload. Unknown object properties produce warnings rather than failures because additive/dynamic fields are common. Review any failure and use `--allow-schema-mismatch` only when current authoritative behavior contradicts the embedded snapshot.

## Language decision

Python remains the best shipping language for this repository. It matches the existing skills and Python 3.9 CI, provides a dependency-free standard-library HTTP runtime, and bundles the modular sources plus the normalized schema into one portable executable file. The weak link is the upstream contract—not Python typing: generating strict models would currently encode missing required fields, incorrect types, absent pagination envelopes, and dynamic placeholder properties as false guarantees.

TypeScript is the strongest alternative if Apply publishes a corrected, versioned OpenAPI contract: its OpenAPI tooling and single-file bundlers would provide excellent editor-time request/response types. Today it would add a Node/npm toolchain while types disappear at runtime and still require the same handwritten correction overlay. Go would provide compile-time models and a binary, but introduces per-platform artifacts and fits this Python-first skill repository less well. Revisit TypeScript after upstream schema-quality checks pass; until then, embedded discovery plus conservative runtime validation is safer.

## Path IDs and lookalikes

| Path resource | Reliable source | Do not substitute |
| --- | --- | --- |
| Application | runtime create/list response | `reference_id` |
| Program | runtime list/create response or `ProgramReference.id` | `identifier` |
| User | `User.id` | email or external/user custom ID |
| Organization | `Organization.id` | organization-team ID |
| Stage | `/api/stages/?program=...` | stage order/index |
| Task | `/api/tasks/?stage=...` | form question identifier |
| Report | `Report.id` | `job_id` |
| UIS import | `UISImportsJob.id` | string `job_id` |
| Fund | `Fund.id` | `site_fund_id` |
| Financial transaction | `FinancialTransaction.id` | `transaction_id` |

Assignments are identified by composite application/stage/reviewer or application/stage/team fields rather than a standalone assignment ID.

## Maintainer refresh workflow

The development repository keeps the raw-derived normalized JSON and provenance separate from the shipped artifact. A maintainer refreshes deliberately, reviews upstream drift, runs tests, and rebuilds the single file. Normal builds and runtime commands never fetch mutable documentation.

The update generator strips large code-sample extensions but retains paths, descriptions, parameters, request/response schemas, and components. It records the raw document's checksum because the endpoint currently exposes no useful OpenAPI revision beyond version `1`.

## Official documentation

- [Apply Connect documentation](https://smapply.io/api/documentation/)
- [Component schemas](https://smapply.io/api/documentation/#?route=cmp--schemas)
- [Raw OpenAPI YAML](https://smapply.io/api/openapi.yaml)
