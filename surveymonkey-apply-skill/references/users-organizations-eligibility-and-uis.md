# Users, organizations, eligibility, and UIS imports

## Surface

| Surface | Operations |
| --- | --- |
| `/api/users/`, `/api/users/{id}/` | user GET/POST/PATCH/DELETE |
| `/api/users/{id}/eligibility/` | eligibility GET/PATCH/PUT/DELETE |
| `/api/organizations/`, `/api/organizations/{id}/` | organization GET/POST/PATCH/DELETE |
| `/api/organizations/{id}/members/` and item route | member GET/POST/PATCH/DELETE |
| `/api/organizations/{id}/teams/` and item route | organization-team GET/POST/PATCH/DELETE |
| `/api/organizations/{id}/eligibility/` | eligibility GET/PATCH/PUT/DELETE |
| `/api/uis/` | UIS mapping GET/PATCH |
| `/api/uisimports/`, `/api/uisimports/{id}/` | import list/start/status |

## Users and organizations

Before user creation, list required custom fields for the intended role. The endpoint prose supports creating applicant, recommender, and reviewer users; do not rely on the broader role enum in the schema. Resolve a user by numeric `User.id`, not email or an external identifier.

Organization creation requires a name and primary-admin user ID. Members must already exist as Apply users. Organization member roles/status and organization-team membership are separate from review-team membership.

Removing an organization member can reassign that member's organization applications to the primary admin; the primary admin cannot be removed. An organization-team delete with `remove_members=1` can also remove people from the organization. Review and authorize those switches separately.

Apply documents prose-only invitation headers `apply-notify: true` and optional `apply-notify-message`. Notification is an external side effect: review the recipients/message, obtain authority, pass headers deliberately, and verify membership plus delivery through the appropriate channel rather than assuming HTTP success proves receipt.

User removal deletes submitted applications, reviews, and recommendations. Organization deletion deletes its applications. Enumerate and name those cascades before confirmation.

## Eligibility

No separate questionnaire/schema endpoint is documented. Obtain question IDs, names, current values, and completion state from a trusted eligibility GET or tenant configuration; never invent them.

Use this sequence:

1. GET the user/organization eligibility resource.
2. Retain all untouched question responses and `is_completed` state.
3. Treat PUT as a complete replacement. The user endpoint says existing eligibility is replaced; apply the same conservative assumption to organization PUT.
4. Use PATCH only for deliberate partial changes.
5. Set `is_completed` intentionally; it affects workflow state.
6. GET again and compare touched responses and completion state.

The prose examples and `Response` schema disagree on `value` versus `response`; inspect the live resource before building payloads. DELETE removes the entire eligibility profile and requires explicit confirmation. A 404 may mean eligibility is not enabled.

## User Information System imports

UIS maps CSV columns to user fields. First name, last name, and email mappings are required; optional mappings include timezone, a unique-ID applicant custom field, and arbitrary CSV-column-to-custom-field IDs. The OpenAPI models some dynamic keys literally, so read the live mapping.

Import workflow:

1. GET `/api/uis/` and verify the mapping against the CSV headers.
2. Validate CSV encoding, header uniqueness, required columns, roles/custom-field values, and row count locally.
3. POST the CSV as `application/octet-stream` to `/api/uisimports/` with `--body-file`.
4. Retain the returned numeric import ID (not its string `job_id`).
5. Poll `/api/uisimports/{id}/` until finished/error.
6. Treat completion as successful only after reviewing status, processed versus total rows, warnings, errors, and resulting users.

An import can partially process before erroring. Never blindly replay it; inspect processed rows and existing users first.

## Official documentation

- [Users](https://smapply.io/api/documentation/#?route=get-/api/users/)
- [Organizations](https://smapply.io/api/documentation/#?route=get-/api/organizations/)
- [User eligibility](https://smapply.io/api/documentation/#?route=get-/api/users/{id}/eligibility/)
- [UIS mappings and imports](https://smapply.io/api/documentation/#?route=get-/api/uis/)
