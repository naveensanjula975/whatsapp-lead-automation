# Architecture

LeadFlow AI is a modular monolith. One Python codebase runs as three processes (API, worker and scheduler), and a Next.js application is the user interface.

```mermaid
flowchart LR
  customer[Customer on WhatsApp] <--> meta[Meta Cloud API]
  meta -- signed webhooks --> api[API: FastAPI]
  staff[Staff browser] -- REST with Firebase ID token --> api
  staff -. read-only live updates .-> fs[(Firestore)]
  api --> fs
  api -- task ids --> redis[(Redis)]
  beat[Scheduler: Celery Beat] --> redis
  redis --> worker[Worker: Celery]
  worker --> fs
  worker --> files[(Firebase Storage)]
  worker -- send message --> meta
  worker --> ai[OpenAI or Anthropic]
```

| Process | Job | Instances |
|---|---|---|
| API | Authenticates requests, stores webhooks, serves the user interface | Any number |
| Worker | Everything slow: webhook processing, AI, sending, automations, knowledge, ad data | Any number |
| Beat | Queues periodic scans | Exactly one |

## Code layout

```
backend/app/
  api/          HTTP only: parse, check access, call a service
  core/         errors, logging, middleware, small helpers
  platform/     ports and adapters: document store, queue, cache, files, vault
  modules/      business logic: identity, businesses, crm, messaging, ai, knowledge,
                automation, catalog, campaigns, analytics, billing, privacy, admin
  worker/       Celery application and task handlers
  container.py  the only place that chooses concrete adapters
frontend/src/
  app/          pages: public, sign-in, /app (business) and /admin (platform)
  components/   shared and feature components
  lib/          API client, live listeners, types, formatting
firebase/       security rules, indexes, emulator image
```

Services depend on protocols such as `DocumentStore` and `WhatsAppProvider`, never on a vendor's library. Tests replace every adapter with an in-memory version, and local development replaces Meta and AI with labelled mocks.

## From advertisement to answer

```mermaid
sequenceDiagram
  participant M as Meta
  participant A as API
  participant F as Firestore
  participant W as Worker
  participant AI as AI provider
  M->>A: POST webhook
  A->>A: Verify signature over the raw body
  A->>F: Create webhook_events (id = hash of message id)
  A-->>M: 200
  A->>W: webhook.process
  W->>F: Find the business from the phone number id
  W->>F: Resolve customer, lead with ad referral, conversation, message
  W->>W: ai.reply and automation.dispatch
  W->>AI: Verified facts plus untrusted text, as JSON
  AI-->>W: Structured answer
  W->>W: Validate, check grounding, decide on handover
  W->>F: Store outgoing message
  W->>W: Recheck mode, consent, window and limits
  W->>M: Send
  M->>A: sent, delivered, read (same path)
```

## Reliability

- **No lost webhooks.** Events are stored before they are queued. If Redis is down, Meta still gets a 200, and the scheduler resubmits events that stay pending for more than two minutes.
- **Duplicates are harmless.** Webhook, message, AI run and analytics ids are derived from the source event. Creating the same id twice fails safely.
- **Retries.** Temporary faults are retried up to six times with exponential backoff and jitter, respecting `Retry-After`. Permanent faults go straight to `dead_letters`, and the task's fallback runs. For example, a failed AI reply becomes a handover to a person.
- **Failed webhooks can be repeated.** A webhook that used up its retries is kept until it expires. An administrator can queue it again after the cause is fixed.
- **Outages are reported as temporary.** When Firestore, Firebase Auth, the queue or a provider does not answer, the API returns 503 with `temporarily_unavailable`, not a general error.
- **Unknown send outcome.** If the connection drops after a send request leaves, the message is marked as failed and is not repeated. Staff see it and decide. Sending a customer the same message twice was judged worse.
- **Crash recovery.** AI runs and sends take a short lease. If a worker dies, the redelivered task waits for the lease to end and then finishes or reports the work.

## Tenancy and access

Business data lives under `businesses/{business_id}/…`, so a query cannot span tenants. On every request the API verifies the ID token, loads the membership for the business in the URL, and checks the role's permission. A missing business and someone else's business give the same 404. See [SECURITY.md](SECURITY.md).

## Real-time updates

The browser listens to five Firestore collections: conversations, messages, conversation notes, leads and notifications. Security rules permit reads by active members only and deny every write. All changes go through the API ([ADR-0003](adr/0003-read-only-listeners.md)).

## Automations

A workflow is a graph with one trigger, conditions that branch, and actions. The backend validates it on publishing, stores an immutable version and records each run's steps. Loops are prevented by a depth limit of 3, a limit of 20 runs per lead per hour, and a rule against cycles. Follow-ups are Firestore records that the scheduler polls every minute ([ADR-0004](adr/0004-scheduled-followups.md)), so they survive a Redis restart and can be cancelled.

## Observability

Logs are JSON with a request id and without message text or tokens. `X-Request-ID` is returned on every response and included in error bodies. Set `SENTRY_DSN` to report backend errors without personal data. The admin area shows integration health and failed tasks.

Beat queues the follow-up scan every minute, and the worker that runs it writes a heartbeat to Redis that lasts five minutes. `/health/background` fails when the heartbeat is gone, so one check covers Beat, the queue and the worker. [OPERATIONS.md](OPERATIONS.md) lists the alerts to set and what to do about each.

## Known limits

- Search matches the starts of words in names and phone numbers, not free text in messages.
- Analytics are rolled up by day in the business timezone. Changing the timezone does not rewrite past days.
- The brute-force vector index reads up to 2,000 chunks per search. Use `VECTOR_BACKEND=firestore` outside development.
- Monthly usage is one document per business, which Firestore can update about once per second. A business with more traffic than that needs sharded counters.
- If Redis loses its data, messages that were only queued stay on "Queued" until a person sends them again.
- With `CHECK_REVOKED_TOKENS` on, every API request also calls Firebase Auth. This makes revocation immediate and adds a little time to each request.
- Audio messages are stored and passed to a person. They are not transcribed.

## Decisions

See [adr/](adr/).
