# Financial management

## Read-only API surface

The documented financial endpoints are read-only:

| Surface | Meaning |
| --- | --- |
| `/api/awards/`, `/api/awards/{id}/` | application decisions/awards |
| `/api/payments/`, `/api/payments/{id}/` | payments against awards |
| `/api/financial-transactions/`, item route | money movements |
| `/api/funds/`, `/api/funds/{id}/` | funds and balances |
| `/api/budgets/`, `/api/budgets/{id}/` | program/fund budgets |

Do not describe the skill as capable of writing financial records through Apply Connect unless the current official documentation adds a write operation and the user explicitly authorizes it.

## Relationships and identifiers

Useful navigation:

- award/decision → payment references;
- payment → transaction references and payment status;
- fund → program balances/budgets;
- application/program transactions → award/payment/fund references.

Several identifiers look interchangeable but are not:

- award ID is not application ID;
- fund `id` is not `site_fund_id`;
- financial transaction `id` is not `transaction_id`;
- payment ID is not payment-status ID;
- program-balance ID is not program ID or fund ID.

Resolve each from its live endpoint/reference object before following relationships.

## Retrieval discipline

These endpoints require the tenant's Financial Management feature and caller permissions. A 404 can therefore mean disabled/invisible, not absent.

Use narrow filters for program, application, payment status/date, fund, award source, transaction type, or identifiers as supported by the endpoint. Run `describe` because several filter types in the current source are inconsistent—for example, some date/filter fields are typed incorrectly and financial transaction enum prose does not cover every declared value.

Financial responses can contain sensitive amounts, sources, balances, applicant relationships, and transaction details. Retrieve the minimum scope, avoid chat/log dumps, and protect any exported JSON.

To reconcile:

1. resolve one canonical program/application/fund;
2. list awards and retain their referenced payment IDs;
3. retrieve payments and their transaction references/status;
4. retrieve corresponding financial transactions;
5. compare currency/amount/status/source without silently coercing missing or blank values;
6. report unexplained gaps rather than inventing joins.

## Official documentation

- [Awards](https://smapply.io/api/documentation/#?route=get-/api/awards/)
- [Payments](https://smapply.io/api/documentation/#?route=get-/api/payments/)
- [Financial transactions](https://smapply.io/api/documentation/#?route=get-/api/financial-transactions/)
- [Funds](https://smapply.io/api/documentation/#?route=get-/api/funds/)
- [Program fund budgets](https://smapply.io/api/documentation/#?route=get-/api/budgets/)
