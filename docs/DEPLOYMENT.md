# Deployment

The frontend runs on Vercel. The API, worker and scheduler run on Google Cloud Run, with Firestore, Firebase Auth and Storage, a managed Redis and Secret Manager.

> These steps have not been carried out yet. Go through them in staging first. They create paid resources, so check current prices.

## Environments

| Environment | Firebase | Providers | Purpose |
|---|---|---|---|
| `development` | Emulators | Mocks by default | Your computer |
| `testing` | In-memory | Mocks | Automated tests |
| `staging` | Its own project | Live test accounts or mocks | Rehearsal |
| `production` | Its own project | Live only | Customers |

Never share a Firebase project, Redis, Meta app or encryption key between staging and production.

## 1. Prepare Google Cloud

Repeat for each environment.

1. Set up Firebase as described in [FIREBASE_SETUP.md](FIREBASE_SETUP.md).
2. Enable the APIs:

   ```sh
   gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
     redis.googleapis.com iamcredentials.googleapis.com firestore.googleapis.com
   ```

3. Create an Artifact Registry Docker repository named `leadflow` in your region.
4. Create two service accounts: one to run the services, with the roles in FIREBASE_SETUP.md, and one for deployment. The deployment account needs Cloud Run Admin, Artifact Registry Writer, Firebase Rules Admin, Cloud Datastore Index Admin, Service Usage Consumer, and Service Account User on the runtime account.
5. Set up [Workload Identity Federation](https://cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines) for your GitHub repository, limited to that repository. Do not create key files.

### Redis

Create a managed Redis 7 instance, such as Memorystore, in the same region and network.

- Set `maxmemory-policy` to `noeviction`. Other policies can delete queued tasks.
- Turn on authentication and encryption in transit, and use a `rediss://` address. If the server uses a private certificate authority, the image must trust it.
- Redis holds the task queue, rate limits and cached answers. If it is lost, webhooks and follow-ups are resubmitted from Firestore. A send, AI reply or knowledge import that was only queued may need a person to repeat it.

### Secrets

Create these in Secret Manager: `META_APP_SECRET`, `META_WEBHOOK_VERIFY_TOKEN`, `CREDENTIAL_ENCRYPTION_KEYS`, `REDIS_URL`, `OPENAI_API_KEY`, and if used `ANTHROPIC_API_KEY` and `SENTRY_DSN`. To avoid leaving a value in your shell history:

```sh
read -rs VALUE && printf '%s' "$VALUE" | gcloud secrets create META_APP_SECRET --data-file=- ; unset VALUE
```

Keep an offline copy of `CREDENTIAL_ENCRYPTION_KEYS`. Without it, every business must reconnect its numbers.

## 2. Configure GitHub

Copy `deploy/env.example.yaml` to `deploy/staging.env.yaml` and `deploy/production.env.yaml`, fill in the values and commit them. They must not contain secrets.

The backend checks its settings when it starts and lists every problem in the log:

| Setting | Staging and production | Production also |
|---|---|---|
| `META_APP_SECRET`, `META_WEBHOOK_VERIFY_TOKEN` | Not the development values | |
| `CREDENTIAL_ENCRYPTION_KEYS` | Present | |
| `FRONTEND_URL`, `CORS_ORIGINS` | Start with `https://`, no wildcard | |
| `REDIS_URL` | Not `localhost` | |
| `VECTOR_BACKEND` | Either value | `firestore` |
| The four `*_PROVIDER` settings | Mock or live | Live only |

In the repository settings, protect `main` so that it accepts only pull requests that passed CI.

Create the GitHub environments `staging` and `production`, add required reviewers, and set these variables in each:

| Variable | Example |
|---|---|
| `GCP_PROJECT_ID`, `GCP_REGION` | `leadflow-staging`, `asia-south1` |
| `WORKLOAD_IDENTITY_PROVIDER` | `projects/123/locations/global/workloadIdentityPools/github/providers/github` |
| `DEPLOY_SERVICE_ACCOUNT`, `RUNTIME_SERVICE_ACCOUNT` | Service account addresses |
| `VPC_NETWORK`, `VPC_SUBNET` | The network that reaches Redis |
| `CLOUD_RUN_SECRETS` | `META_APP_SECRET=META_APP_SECRET:latest,REDIS_URL=REDIS_URL:latest,…` with every secret above that you use |

## 3. Deploy the backend

Run the **Deploy backend** workflow and choose the environment. The workflow:

1. stops if CI has not passed for this commit, if the settings file is missing, or if production is deployed from a branch other than `main`
2. builds the image
3. deploys Firestore rules and indexes, then the API, worker and scheduler
4. checks `/api/v1/health/ready` and `/api/v1/health/background`

After an update, the background check can pass for up to five minutes because of the previous version. Look at **Admin, Integration health** again after that time.

- The worker and Beat use Cloud Run worker pools, which suit processes without HTTP. Confirm that they are available in your region, and check the command's flags with `gcloud run worker-pools deploy --help`.
- If worker pools do not suit you, run the same image on GKE or a small virtual machine.
- Beat must have exactly one instance.
- The API accepts unauthenticated connections at the network level, because browsers and Meta call it. The application authenticates each request.

## 4. Deploy the frontend

1. Import the repository into Vercel and set the root directory to `frontend`.
2. Set all `NEXT_PUBLIC_*` variables from `.env.example`, with `NEXT_PUBLIC_USE_FIREBASE_EMULATORS=false`. Use separate values for preview and production.
3. Add the domain to `CORS_ORIGINS` and `FRONTEND_URL` in the backend settings and to the authorised domains in Firebase.

Vercel preview addresses change with each deployment. Give staging a fixed domain rather than allowing a wildcard.

## 5. After deployment

1. Check `/api/v1/health/ready` and `/api/v1/health/background`.
2. Create the first administrator ([instructions](FIREBASE_SETUP.md#first-platform-administrator)).
3. Configure the webhook in Meta ([instructions](META_SETUP.md)).
4. Write to the test number and follow the message through to the reply and its read status.
5. Set up the uptime checks and alerts in [OPERATIONS.md](OPERATIONS.md#what-to-watch).
6. Before you invite customers, complete the [launch checklist](OPERATIONS.md#before-launch).

## Scaling

- API: more instances. Each request holds a thread while it runs.
- Worker: more instances or a higher `--concurrency`. The bottleneck is usually the AI provider or Meta's rate limit.
- The follow-up scan queues up to 200 due tasks per minute. Raise the limit in `automation/scheduler.py` if you need more.

## Roll back

```sh
gcloud run revisions list --service leadflow-api --region REGION
gcloud run services update-traffic leadflow-api --region REGION --to-revisions REVISION=100
```

Deploy the worker and Beat again with the previous image tag, which is the commit id. Firestore has no schema migrations, so new code must accept old documents. Do not remove an index in the same release as the code that stops using it.

## Backup and recovery

Turn on both of these in production:

```sh
gcloud firestore databases update --database='(default)' --enable-pitr
gcloud firestore backups schedules create --database='(default)' --recurrence=daily --retention=14d
```

Point-in-time recovery covers mistakes from the last seven days. Turn on object versioning or soft delete for the storage bucket.

**Restore**

1. Pause the worker and Beat, so that nothing is sent while the data is old.
2. Restore the backup into a new database with `gcloud firestore databases restore`.
3. Check it, then export the collections you need and import them into `(default)`. An import overwrites documents with the same id and does not delete others.
4. Delete again the customers whose deletion was requested after the backup was taken. The `customer.deleted` entries in the live audit logs list them, so export those logs before you import.
5. Look at follow-ups that are now overdue, and cancel those that should not be sent.
6. Start the worker and Beat.

Decide how much data loss and downtime you accept, and rehearse a restore in staging before launch and twice a year.

## Troubleshooting

| Problem | Check |
|---|---|
| The service does not start | The log lists insecure or missing settings by name |
| The workflow stops with "CI has not passed" | Wait for CI on this commit, or fix it. For a branch, open a pull request so that CI runs |
| Readiness returns 503 | `checks` in the response shows whether Redis or Firestore failed |
| The background check returns 503 | The logs of the worker and Beat. Both must run and use the same `REDIS_URL` as the API |
| The browser reports a CORS error | `CORS_ORIGINS` contains the exact origin, without a slash at the end |
| Follow-ups never run | Beat is running, and the `scheduled_tasks` indexes are ready |
| Everything happens twice | More than one Beat is running |
