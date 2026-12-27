# ADR-0004: Store follow-ups in Firestore and poll them

**Status:** accepted

## Context
Follow-ups run minutes to 30 days later. They must be visible and cancellable, for example when the customer replies or opts out. Celery's long countdowns live in Redis, are hard to cancel, and are delivered twice when they exceed the visibility timeout.

## Decision
Each follow-up is a `scheduled_tasks` document. Beat queues the due ones every minute. The worker claims each one in a transaction and checks the policy again before sending.

## Consequences
- Follow-ups survive a Redis failure, and staff can see and cancel them.
- They run up to about a minute late.
- Exactly one Beat process must run. Claims make a second one wasteful rather than harmful.
