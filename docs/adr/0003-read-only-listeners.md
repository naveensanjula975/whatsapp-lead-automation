# ADR-0003: Browsers read live data directly but write only through the API

**Status:** accepted

## Context
The inbox must update in real time. Firestore listeners provide that without a WebSocket service, but validating business rules inside security rules is fragile.

## Decision
Rules allow active members to read conversations, messages, conversation notes, leads and notifications. Everything else is denied, including all writes. The API makes every change.

## Consequences
- Validation, permissions, audit entries and plan limits cannot be bypassed.
- Every role that is a member can read those five collections. A role that must not see them would need a rule change.
- Each listener evaluates two extra document reads, which Firestore bills.
