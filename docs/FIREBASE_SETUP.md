# Firebase setup

Local development uses the Firebase emulators and needs no Firebase account. Use a separate Firebase project for staging and for production.

## Emulators

`docker compose up` starts them. To run them yourself, you need Node 22 and Java:

```sh
npx firebase-tools@14 emulators:start --project demo-leadflow --only auth,firestore,storage
```

| Service | Address |
|---|---|
| Emulator interface | http://localhost:4000 |
| Firestore | localhost:8080 |
| Authentication | localhost:9099 |
| Storage | localhost:9199 |

Data disappears when the emulators stop. Run the seed again after a restart. The emulators have no access control, so Compose binds them to your computer only.

## A real project

1. Create a project in the [Firebase console](https://console.firebase.google.com) and turn on the Blaze plan, which Storage and Cloud Run need. This can cost money.
2. **Firestore:** create the `(default)` database in Native mode. You cannot change its region later, so choose one close to your customers and to Cloud Run.
3. **Authentication:** turn on Email/Password and Google. Add your frontend's domain under authorised domains.
4. **Storage:** create the default bucket.
5. **Web app:** register one and copy its configuration to the `NEXT_PUBLIC_FIREBASE_*` variables. These values are public by design. The rules and the API protect the data.
6. Deploy the rules and indexes:

   ```sh
   npx firebase-tools@14 login
   npx firebase-tools@14 deploy --only firestore,storage --project YOUR_PROJECT
   ```

7. Wait until every index is ready in the console before you use the application.

### Backend identity

Cloud Run uses its service account. Do not create key files. Grant it:

| Role | Why |
|---|---|
| Cloud Datastore User | Read and write Firestore |
| Storage Object Admin, on the bucket | Files |
| Firebase Authentication Admin | Verify, revoke and disable users |
| Service Account Token Creator, on itself | Sign temporary file links |
| Secret Manager Secret Accessor | Read secrets |

## First platform administrator

After the person has signed up, run this from `backend/` with your own Google credentials (`gcloud auth application-default login`):

```sh
ENVIRONMENT=staging FIREBASE_PROJECT_ID=YOUR_PROJECT … uv run python -m scripts.grant_admin person@example.com
```

`…` stands for the other settings that a deployed environment requires: `META_APP_SECRET`, `META_WEBHOOK_VERIFY_TOKEN`, `CREDENTIAL_ENCRYPTION_KEYS`, `REDIS_URL`, `FRONTEND_URL` and `CORS_ORIGINS`. The script does not connect to Redis. For production, set `ENVIRONMENT=production`, `VECTOR_BACKEND=firestore` and the live providers with their keys as well. The script asks for confirmation and names the project. Make sure that no emulator variable is set.

## Troubleshooting

| Problem | Cause |
|---|---|
| "Development mode only runs against the Firebase emulators" | `FIRESTORE_EMULATOR_HOST` is not a real environment variable. Start with `uv run --env-file ../.env …` |
| `The query requires an index` | Deploy the indexes, or add the missing one. The error contains a link |
| The inbox loads but does not update live | Rules are not deployed, or the user's email is not verified |
| `auth/unauthorized-domain` | Add the domain in the Authentication settings |
| File links fail when deployed | The service account cannot sign. Grant Token Creator on itself |
