# Authentication and transport

## Resolve the tenant and identity

Apply's OpenAPI document declares only a relative `/` server. Every request therefore needs the exact site-specific HTTPS origin, normally `https://TENANT.smapply.io`. Credentials are tied to both one Apply user and one site; permissions and visible resources are those of that user.

Run:

```text
smapply profiles
smapply spec-info
```

Do not infer a tenant from a copied object ID or from another Apply site. The CLI rejects server URLs containing credentials, paths, queries, fragments, or non-HTTPS schemes.

## Initial credentials

There is no documented authorization-code or device flow. The user logs into the tenant, opens **Integrations Hub → Apply Connect**, and generates:

- access token;
- refresh token;
- client ID;
- client secret, displayed only once.

The user then runs `configure` interactively. The CLI never accepts these secret values as arguments. Profiles live under `tokens/`; do not read them directly. `profiles` exposes only the profile name, tenant, storage source, timestamps, and whether refresh is configured.

An existing stored profile is never overwritten implicitly. Replacing one requires `configure --replace`; this discards the old rotating credentials. Confirm the profile and both tenant origins before replacement, especially when the old refresh token cannot be recovered from Apply.

Environment credentials are opt-in. Set `SMAPPLY_SERVER` and `SMAPPLY_ACCESS_TOKEN` (plus optional refresh values), confirm that `smapply profiles` lists the reserved `environment` profile, and pass `--profile environment` on every intended command. Ambient variables never override `default`, `production`, or another stored profile; this prevents a shell environment from silently redirecting a request to the wrong tenant.

## Refresh and revocation

`smapply refresh --profile NAME` posts form-encoded data to `/api/o/token/`. A successful response contains a new access token **and a new refresh token**; the CLI replaces both in one atomic local write while holding a per-profile lock.

The documentation says access tokens expire after 30 days, while its example returns `expires_in: 7200`. Do not hard-code either. Retain and report the actual `expires_in` value when present.

Do not automatically refresh on every 403. Apply documents 403 for both token expiry and insufficient permissions. Check the tenant's integration settings and the caller's resource permission first.

`revoke-token --token access|refresh --confirm` calls `/api/o/revoke_token/`. Revoking an access token leaves the refresh token capable of creating a replacement. Revoking a refresh token also revokes the associated access token. The local profile is deliberately retained until the user chooses to remove or reconfigure it.

A lost refresh/revocation response has an ambiguous outcome. Never retry blindly: a refresh may already have rotated the only usable refresh token.

## Pagination

The official overview says list responses contain `results`, `next`, and `previous`, default to 25 results, and accept `per_page`. Samples also use `per_page`; the OpenAPI file omits all of this and models lists as arrays.

Use `--all-pages` for a bounded complete list. It follows `next` rather than guessing from page length and verifies that each absolute next URL has the configured HTTPS origin and `/api/` path. The aggregate response puts the combined records in `data` and preserves every per-page envelope field except `results` in `page_metadata`; inspect fields such as `filters_applied`, `count`, `page`, `num_pages`, and `sort` when present. Set a deliberate lower `--max-pages` when a large tenant could return more data than the task needs. The CLI also stops before retaining more than 50,000 results or 32 MiB of response JSON; use narrower filters or fetch individual pages when a larger export is intentional.

Prefer narrow server-side filters. `--all-pages` can expose or retain substantially more applicant, reviewer, or financial data than necessary.

## Retries and ambiguous writes

The CLI automatically retries only GET/HEAD/OPTIONS on 429, 502, 503, 504, and transport failures, with a bounded delay. POST/PUT/PATCH/DELETE are attempted once because Apply documents no idempotency key.

After a write timeout or connection loss:

1. inspect the exact item or a narrow filtered list;
2. inspect async status or `/api/log/` when relevant;
3. decide whether the intended state exists;
4. retry only if the first call demonstrably did not apply.

An API-log record proves that Apply handled a call, not that a notification, automation, import, or downstream business action completed.

## Status interpretation

- `400`: invalid request; error bodies are not schema-defined.
- `401`: unauthenticated.
- `403`: expired/invalid token **or** insufficient permission.
- `404`: missing, invisible to the caller, or feature not enabled.
- `409`: documented for some async conflicts, notably a report already queued/generating; inspect status.
- `429`: rate limited; no public numeric quota is documented.

Keep response bodies available for diagnosis without copying sensitive content into logs or chat unnecessarily.

## Official documentation

- [Apply Connect authentication and endpoints](https://smapply.io/api/documentation/#authentication?route=auth)
- [Token refresh](https://smapply.io/api/documentation/#?route=post-/api/o/token/)
- [Token revocation](https://smapply.io/api/documentation/#?route=post-/api/o/revoke_token/)
