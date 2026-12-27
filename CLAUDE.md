# LeadFlow AI

Multi-tenant WhatsApp lead management. FastAPI, Celery and Firestore in `backend/`; Next.js in `frontend/`. Read `docs/ARCHITECTURE.md` first and `docs/PROGRESS.md` for the current state.

## Commands

```sh
# backend/
uv sync
uv run pytest                      # in-memory, no services needed
uv run pytest tests/test_ai.py -k grounding
uv run ruff check . && uv run mypy app

# frontend/
npm run lint && npm run typecheck && npm test
npm run test:rules                 # needs Java 25, port 8080 free
npm run test:e2e                   # needs the seeded Compose stack

# root
docker compose up --build
docker compose run --rm seed
```

Outside Docker, start backend processes with `uv run --env-file ../.env …`. Google's libraries read emulator hosts only from real environment variables.

## Structure

- `api/` parses, checks access and calls one service. Business rules belong in `modules/`.
- `platform/` holds ports and adapters. Only `container.py` chooses adapters.
- Background work: add a handler to `worker/handlers.py` and queue it by name with ids only.
- The frontend writes through the API only. Firestore listeners are read-only.

## Rules that must hold

- Every tenant route gets its `TenantContext` from the access dependency with a permission. Never use a business id from a request body.
- Another tenant's data gives the same 404 as missing data.
- Verify webhook signatures over the raw body, before parsing.
- Every outgoing WhatsApp message goes through `OutboundService.send`, so the policy is checked when queued and when sent. No bulk sending.
- The model has no tools. AI output never changes orders, payments, bookings or customer details.
- Never show an invented figure. Unavailable data is `null` in the API and "Unavailable" in the interface. Label simulated data.
- Never log message text, tokens or phone numbers. Never return a stored credential.
- Do not weaken a security check to make a test pass.

## Conventions

- Money is integer hundredths in `*_minor`. Times are UTC. Take the time from the injected clock, not `datetime.now()`.
- Tasks can run twice. Derive ids with `stable_id`, or claim work in a transaction. Reads come before writes in a transaction.
- Raise `RetryableError` for temporary faults and an `AppError` subclass for permanent ones.
- A new filter and sort combination needs an index in `firebase/firestore.indexes.json`. The emulator does not report a missing one.
- New personal data must be added to `modules/privacy.py`, for both export and deletion.
- Top-level records that should not be kept forever need `expires_at` and a TTL entry in `firebase/firestore.indexes.json`.
- After an API change, update `frontend/src/lib/types.ts` (or `admin.ts`) and `docs/API.md`.
- After adding a log event that needs attention, a health check or a startup check, update `docs/OPERATIONS.md` or `docs/DEPLOYMENT.md`.
- Interface text: sentence case, plain verbs, say what to do next. Teal means the AI is in control, marigold means a person is.

## Before finishing

Run the checks above and report real results. Update `docs/PROGRESS.md`, and add an ADR for an architectural decision. Ask before deploying, using paid services or deleting data.
