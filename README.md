# LeadFlow AI

LeadFlow AI turns WhatsApp messages from advertisements into tracked leads. It answers customers from a business's own products and policies, hands over to staff when it should, and reports what each campaign brought in. One installation serves many businesses.

> **Status:** the code is written for a first version, but has not been run or tested yet. It is not ready for customers. See [docs/PROGRESS.md](docs/PROGRESS.md) for the current state and the [launch checklist](docs/OPERATIONS.md#before-launch) for what is missing.

## Features

- Shared inbox with live updates, AI replies, staff takeover, notes and suggestions
- Leads with score, status, source advertisement and activity timeline
- Answers in English, Sinhala, Tamil and mixed writing, checked against stored prices and policies
- Visual automation builder and follow-ups that respect consent and WhatsApp's 24-hour window
- Products, stock, carts and orders
- Campaign and team reports from stored events
- Roles, plans, usage limits, audit log and a platform administration area

## Start with Docker

You need Docker with Compose 2.24 or later. No accounts or keys are needed: WhatsApp, AI and Firebase are simulated.

```sh
docker compose up --build
```

When it is running, add demonstration data from a second terminal:

```sh
docker compose run --rm seed
```

Open http://localhost:3000 and sign in with the password `demo-password`:

| Account | Role |
|---|---|
| `owner@demo.example` | Owner |
| `manager@demo.example` | Manager |
| `sales@demo.example` | Sales agent |
| `support@demo.example` | Support agent |
| `admin@demo.example` | Platform administrator |

Send a message as a customer and watch it arrive in the inbox:

```sh
docker compose run --rm seed python -m scripts.simulate_webhook \
  "How much is the linen shirt?" --ad 120000000000001 --url http://api:8000
```

| Service | Address |
|---|---|
| Application | http://localhost:3000 |
| API documentation | http://localhost:8000/docs |
| Firebase emulators | http://localhost:4000 |

## Start without Docker

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.12), Node 22 or later, Java, and Redis.

```sh
cp .env.example .env
grep '^NEXT_PUBLIC_' .env.example > frontend/.env.local
(cd backend && uv sync)
(cd frontend && npm install)
```

Then run each of these in its own terminal:

```sh
redis-server
npx firebase-tools@14 emulators:start --project demo-leadflow --only auth,firestore,storage
cd backend && uv run --env-file ../.env uvicorn app.main:build_app --factory --reload --port 8000
cd backend && uv run --env-file ../.env celery -A app.worker.celery_app worker --loglevel=info
cd backend && uv run --env-file ../.env celery -A app.worker.celery_app beat --schedule=/tmp/celerybeat-schedule
cd frontend && npm run dev
```

Add the data with `cd backend && uv run --env-file ../.env python -m scripts.seed`.

`--env-file` matters: Google's libraries read the emulator addresses from real environment variables, not from `.env`.

The first runs create `backend/uv.lock` and `frontend/package-lock.json`. Commit both, because CI needs them.

## Configuration

[.env.example](.env.example) lists every variable with an explanation. The most important:

| Variable | Purpose |
|---|---|
| `ENVIRONMENT` | `development`, `testing`, `staging` or `production` |
| `WHATSAPP_PROVIDER`, `AI_PROVIDER`, `EMBEDDING_PROVIDER`, `MARKETING_PROVIDER` | `mock` or a live provider |
| `META_APP_SECRET`, `META_WEBHOOK_VERIFY_TOKEN` | Webhook security |
| `CREDENTIAL_ENCRYPTION_KEYS` | Encrypts each business's access tokens |
| `NEXT_PUBLIC_*` | Public frontend settings |

Never commit `.env`. Staging and production refuse to start with development secrets or addresses ([full list](docs/DEPLOYMENT.md#2-configure-github)).

## Documentation

| Document | For |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) and [decisions](docs/adr/) | How it works and why |
| [Database](docs/DATABASE.md) | Collections, indexes, retention |
| [API](docs/API.md) | Endpoints, permissions, errors |
| [Meta setup](docs/META_SETUP.md) | WhatsApp numbers, webhooks, ads |
| [Firebase setup](docs/FIREBASE_SETUP.md) | Emulators and real projects |
| [AI configuration](docs/AI_CONFIGURATION.md) | Providers, safety, cost |
| [Security](docs/SECURITY.md) | Controls, key rotation and the security checklist |
| [Testing](docs/TESTING.md) | Commands and coverage |
| [Deployment](docs/DEPLOYMENT.md) | Cloud Run, Vercel, backup and recovery |
| [Operations](docs/OPERATIONS.md) | Monitoring, incidents, routine work and the launch checklist |
| [Plan](docs/DEVELOPMENT_PLAN.md) and [progress](docs/PROGRESS.md) | What is done and what is next |

## Troubleshooting

| Problem | Solution |
|---|---|
| A port is in use | Stop the other program. The stack uses 3000, 4000, 8000, 8080, 9099 and 9199 |
| "Development mode only runs against the Firebase emulators" | Start the backend with `uv run --env-file ../.env …` |
| Sign-in fails for the demo accounts | Run the seed. The emulators lose their data when they stop |
| Messages stay on "Queued" | The worker is not running |
| `CORS_ORIGINS` cannot be parsed | Keep the single quotes around the JSON value in `.env` |
| The frontend build cannot fetch fonts | It downloads them from Google Fonts and needs internet access |

More: [Meta](docs/META_SETUP.md#troubleshooting), [Firebase](docs/FIREBASE_SETUP.md#troubleshooting), [AI](docs/AI_CONFIGURATION.md#troubleshooting), [deployment](docs/DEPLOYMENT.md#troubleshooting).
