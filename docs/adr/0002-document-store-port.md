# ADR-0002: A document-store port in front of Firestore

**Status:** accepted

## Context
Business logic needs transactions, filters and pagination. Calling the Firestore client directly would tie every test to the emulator.

## Decision
Services depend on a small `DocumentStore` protocol: get, create, set, update, delete, query, count and transactions. `FirestoreStore` implements it for real use, and `MemoryStore` for unit tests. `TenantRepository` adds the business id to every path.

## Consequences
- Tests are fast, and tenant scoping lives in one place.
- Only features both stores support can be used.
- `MemoryStore` cannot detect a missing index or real contention. The seed script and the end-to-end tests exercise `FirestoreStore` against the emulator, which also does not enforce composite indexes. Check new queries in staging.
