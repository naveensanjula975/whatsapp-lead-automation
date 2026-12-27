# API

Base path: `/api/v1`. In development, interactive documentation is at `http://localhost:8000/docs` and the specification at `/openapi.json`. Both are off in staging and production.

## Conventions

**Authentication.** Send a Firebase ID token: `Authorization: Bearer <token>`. The email address must be verified. Webhooks and health checks do not use it.

**Lists** return `{"items": [...], "next_cursor": "..." | null}`. Send `cursor` and `limit` (at most 100).

**Errors** always have this shape:

```json
{ "error": { "code": "messaging_policy_blocked", "message": "The 24-hour window has closed. Send an approved template instead.", "details": { "reason": "messaging_window_closed" }, "request_id": "…" } }
```

| Status | Codes |
|---|---|
| 401 | `unauthenticated` |
| 402 | `plan_limit_reached`, `subscription_inactive` |
| 403 | `forbidden`, `email_not_verified`, `business_suspended` |
| 404 | `not_found`, also for another business's data |
| 409 | `conflict`, `messaging_policy_blocked` |
| 422 | `invalid_input`, `invalid_workflow` |
| 429 | `rate_limited` |
| 502 | `provider_rejected` |
| 503 | `temporarily_unavailable` |
| 500 | `internal_error` |

A 503 means that Firestore, Firebase Auth, the queue or a provider did not answer. Try again after a short wait, with the same `idempotency_key` if you were sending a message.

**Rate limits.** 300 requests per minute per user, with lower limits for costly actions: 5 exports, 10 invitation acceptances, 10 website imports, 10 connections, and 20 uploads, suggestions or summaries.

## Account

| Method and path | Purpose |
|---|---|
| `GET /auth/session` | Current user, memberships and permissions |
| `POST /auth/revoke-sessions` | Sign out everywhere |
| `POST /businesses` | Create a business and become its owner |
| `POST /invitations/accept` | Accept with `{ "token": "…" }` |
| `GET /plans` | Plans and limits |

## Business endpoints

All paths below start with `/businesses/{business_id}`. The permission is in the last column.

| Method and path | Permission |
|---|---|
| `GET` (the business itself) | `business:read` |
| `PATCH` (the business itself), `GET /audit-logs` | `business:manage` |
| `GET /members` | `business:read` |
| `PATCH`, `DELETE /members/{uid}` | `team:manage` |
| `GET`, `POST /invitations`; `DELETE /invitations/{id}` | `team:manage` |
| `GET /notifications`; `POST /notifications/{id}/read` | `business:read` |
| `GET /billing/usage`, `GET /billing/invoices`, `POST /billing/checkout` | `billing:manage` |
| `GET /leads`, `GET /leads/{id}`, `GET /leads/{id}/activities` | `leads:read` |
| `POST /leads`, `PATCH /leads/{id}`, `POST /leads/{id}/notes`, `POST /leads/{id}/appointments` | `leads:write` |
| `GET /leads/export` (CSV, at most 10,000 rows) | `data:export` |
| `GET /customers`, `GET /customers/{id}` | `customers:read` |
| `PATCH /customers/{id}`, `PUT /customers/{id}/consent` | `customers:write` |
| `GET /customers/{id}/export` | `data:export` |
| `DELETE /customers/{id}` | `customers:delete` |
| `GET`, `PUT /customers/{id}/cart` | `orders:write` |
| `GET /conversations`, `GET /conversations/{id}` and its `messages`, `notes`, `followups`, attachments | `conversations:read` |
| `PATCH /conversations/{id}` (take over, resume the AI, assign, resolve) | `conversations:reply` |
| `POST /conversations/{id}/messages`, `uploads`, `notes`, `suggestions`, `summary`; `DELETE …/followups` | `conversations:reply` |
| `GET /products`, `GET /products/{id}`, `GET /orders`, `GET /orders/{id}` | `catalog:read` |
| `POST /products`; `PUT`, `DELETE /products/{id}` | `catalog:write` |
| `POST /orders`, `PATCH /orders/{id}` | `orders:write` |
| `/automations`, `/automations/validate`, `/automations/{id}` with `publish`, `pause`, `resume`, `versions` | `automations:manage` |
| `GET /automation-runs`, `POST /automation-runs/{id}/cancel` | `automations:manage` |
| `GET /knowledge`; `POST /knowledge/text`, `files`, `websites`; `DELETE /knowledge/{id}` | `knowledge:manage` |
| `GET /templates` | `conversations:read` |
| `POST /templates`, `POST /templates/sync/{phone_number_id}` | `integrations:manage` |
| `GET /integrations`; `POST /integrations/whatsapp`; `DELETE /integrations/whatsapp/{id}`; `PUT`, `DELETE /integrations/marketing` | `integrations:manage` |
| `GET /analytics`, `/analytics/export`, `/campaigns`, `/campaigns/export` with `start` and `end` (at most 366 days) | `analytics:read` |

### Roles

| Role | Permissions |
|---|---|
| Owner | Everything |
| Manager | Everything except `billing:manage` and `customers:delete` |
| Sales agent | Business, conversations, customers and leads (read and write), catalogue (read), `orders:write` |
| Support agent | As a sales agent, without `leads:write` and `orders:write` |

### Sending a message

`POST /businesses/{id}/conversations/{conversation}/messages` returns 202. The worker sends it, and delivery states arrive through webhooks. Send a unique `idempotency_key`: repeating a request with the same key does not send twice. A 409 with `messaging_policy_blocked` explains why a message is not allowed.

### Unavailable figures

Campaign fields such as `spend_minor` and `return_on_ad_spend` are `null` when Meta has not supplied them. `is_simulated` is true when they come from the mock provider.

## System

| Method and path | Purpose |
|---|---|
| `GET /webhooks/whatsapp` | Meta's verification request |
| `POST /webhooks/whatsapp` | Events, authenticated by `X-Hub-Signature-256` |
| `GET /health/live` | The process is running |
| `GET /health/ready` | Redis and Firestore are reachable; 503 otherwise |
| `GET /health/background` | A worker and the scheduler ran in the last five minutes; 503 otherwise |

## Platform administration

These need the `super_admin` claim, and give no access to customers, messages or leads: `GET /admin/overview`, `health`, `businesses`, `users`, `logs`, `dead-letters`; `PATCH /admin/businesses/{id}`, `/admin/businesses/{id}/subscription`, `/admin/users/{uid}`.

`POST /admin/webhooks/retry` queues up to 200 failed webhooks again and returns `{ "retried": 12 }`. It is recorded in the platform audit log.

## Generated types

With the backend running, `npm run generate:api` in `frontend/` writes `src/lib/api-schema.d.ts` from the specification. The code currently uses the hand-written `src/lib/types.ts`. Compare the two after an API change.
