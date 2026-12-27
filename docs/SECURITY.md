# Security

## Access control

1. The API verifies the Firebase ID token, including revocation, and requires a verified email address.
2. For a business URL it loads `memberships/{business}_{uid}`. The business id from the browser is never trusted without this check.
3. The route's permission is checked against the role.
4. A missing business and someone else's business give the same 404.

Platform administrators are identified by the `super_admin` custom claim. They manage accounts, plans and health, and have no endpoint that returns customers, leads or messages.

Firestore rules allow browsers to read five live collections of a business they belong to. They deny all writes and everything else. Storage is closed to browsers.

## Webhooks

`X-Hub-Signature-256` is checked with HMAC-SHA256 over the raw request body, using a constant-time comparison, before the body is parsed. The business is found from the phone number id or page id that was registered when the number was connected.

## Secrets

- Tenant access tokens are encrypted with AES-256-GCM ([ADR-0005](adr/0005-credential-vault.md)) and never returned by the API.
- Platform secrets come from environment variables, filled by Secret Manager when deployed.
- A deployed backend refuses to start with development secrets or addresses, without encryption keys, with a wildcard or unencrypted CORS origin, or with the authentication emulator configured. Production also refuses mock providers. The full list is in [DEPLOYMENT.md](DEPLOYMENT.md#2-configure-github). Development mode refuses to start without the Firestore emulator.

### Rotate credential keys

1. Create a key: `openssl rand -base64 32`.
2. Set `CREDENTIAL_ENCRYPTION_KEYS` to `new,old` and deploy every service.
3. Run `python -m scripts.rotate_credentials` with the same settings.
4. Set the value to `new` only and deploy again.

Keep the old key as long as you keep database backups that were encrypted with it.

## AI safety

- The model has no tools and cannot change records, take payments or make bookings.
- Customer messages and knowledge documents are passed as JSON data and described to the model as untrusted.
- Output must match a schema. One retry is allowed, then a person takes over.
- Every price, percentage and link in a reply must appear in the business's own data, or the conversation goes to a person.
- Details that the AI extracts are suggestions until an agent accepts them.
- Healthcare businesses: messages that mention health topics are never sent to an AI provider and go to a person. Only a platform administrator can lift this, after a separate privacy and compliance review.

These controls reduce prompt injection. They cannot rule out a misleading sentence that contains no price, percentage or link. Review conversations regularly.

## Messaging abuse

There is no bulk-send feature. Each message passes the consent, 24-hour window, template and frequency rules in `backend/app/modules/messaging/policy.py`, both when it is queued and when it is sent. An opt-out word stops automated and manual messages immediately.

## Other protections

- Request size limits, per-user rate limits, and file type and signature checks on uploads.
- Website imports refuse private and internal addresses.
- CSV exports neutralise spreadsheet formulas.
- Content Security Policy with nonces in the frontend, plus strict headers on the API.
- After sign-in, the browser is sent only to addresses inside the application.
- Logs leave out message text, tokens and submitted values.
- Raw webhooks, finished follow-ups and failed-task records expire ([periods](DATABASE.md#retention-and-deletion)).
- Role changes, exports, deletions, consent changes and integration changes are written to the audit log.

If a secret or an account is compromised, follow [OPERATIONS.md](OPERATIONS.md#a-secret-was-exposed).

If Redis is unavailable, rate limits are not applied until it returns. Authentication, permissions and tenant checks do not depend on Redis.

## Before launch

This list covers security. The complete launch checklist is in [OPERATIONS.md](OPERATIONS.md#before-launch).

- [ ] Independent security review and penetration test
- [ ] Privacy notice, data processing agreements with Meta, Google and the AI provider, and a retention period
- [ ] Legal review of messaging consent in each country you serve
- [ ] Firebase App Check, and a web application firewall in front of the API, if abuse is a concern
- [ ] Multi-factor authentication for owners and platform administrators
- [ ] Alerts on failed tasks, webhook errors and unusual exports

## Report a problem

Add your security contact here before you publish the product.
