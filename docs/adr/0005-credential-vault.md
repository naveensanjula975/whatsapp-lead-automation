# ADR-0005: Encrypt tenant credentials in Firestore

**Status:** accepted

## Context
Each business has its own Meta access tokens. One Secret Manager secret per tenant would add cost, latency and wide permissions for the API.

## Decision
Encrypt tokens with AES-256-GCM and store them in `integration_secrets`. The document path is authenticated with the ciphertext, so a value copied to another business cannot be decrypted. The encryption keys live in Secret Manager. The newest key encrypts and any listed key decrypts.

## Consequences
- A copy of the database alone does not reveal tokens.
- Anyone who controls both the database and the running service can read them.
- Losing the keys means that every business must reconnect.
- `scripts/rotate_credentials.py` completes a key rotation.
