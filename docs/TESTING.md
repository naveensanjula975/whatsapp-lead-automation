# Testing

> No test in this repository has been run yet. The first run will probably find problems. Record the results in [PROGRESS.md](PROGRESS.md).

## Backend

```sh
cd backend
uv sync
uv run pytest --cov=app
uv run ruff check .
uv run mypy app
```

The tests need no network, Redis or Firebase. The `world` fixture in `tests/conftest.py` builds the real services around in-memory adapters, controls the clock and runs queued tasks on demand.

| File | Covers |
|---|---|
| `test_webhooks.py` | Signatures, duplicates, delivery states, retries, failed webhooks, crash recovery, the Meta adapter |
| `test_access.py` | Authentication, roles, tenant isolation, invitations, vault, startup checks on settings, outages, background health |
| `test_ai.py` | Output validation, grounding, handover, health topics, knowledge, provider errors |
| `test_automation.py` | Messaging policy, workflow validation, branches, idempotency, loops, follow-ups |
| `test_business.py` | The full journey from an ad to human takeover, CRM, orders, campaigns, analytics, billing, privacy |

## Frontend

```sh
cd frontend
npm install
npm run lint
npm run typecheck
npm test
npm run build
```

## Firestore rules

Needs Java. It starts its own Firestore emulator on port 8080, so stop the Compose stack first.

```sh
cd frontend && npm run test:rules
```

## End to end

Playwright drives a browser against the whole seeded stack, with signed, simulated WhatsApp webhooks.

```sh
docker compose up --build --detach --wait
docker compose run --rm seed
cd frontend
npx playwright install chromium
npm run test:e2e
```

Set `E2E_BASE_URL` and `E2E_API_URL` for other addresses. Do not point the tests at production.

## Try it by hand

With the stack running and seeded, act as a customer:

```sh
docker compose run --rm seed python -m scripts.simulate_webhook \
  "How much is the linen shirt?" --ad 120000000000001 --url http://api:8000
```

Add `--repeat 3` to check that duplicates are ignored, and `--from 94700000123` for another customer.

## What the tests do not cover

- Real Meta, OpenAI and Anthropic calls. Test these in staging with test accounts.
- The quality of real AI answers, in particular in Sinhala and Tamil.
- Missing composite indexes and TTL policies. The emulator does not enforce either.
- The deployment workflow, alerts, rollback and restore. Rehearse them in staging with [OPERATIONS.md](OPERATIONS.md).
- Load, and several workers competing for the same work.
- Cloud Run, Vercel and managed Redis.
- Sending attachments. In development the emulator's links use HTTP, which the application refuses, so sending an attachment fails there. Test it in staging.

## Rules for new tests

- Test behaviour through a service or the API, not private functions.
- Every new tenant endpoint needs a test that another business gets 404 and that a role without permission gets 403.
- Do not weaken a security check to make a test pass.
