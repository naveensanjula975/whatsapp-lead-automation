# ADR-0006: Analytics from facts and sharded daily rollups

**Status:** accepted

## Context
Reports must come from stored events. Counting raw documents on each page view is slow and expensive, and a single counter document per day would become a write hotspot.

## Decision
Every measurable event writes one fact with a derived id, and increments one of five shards for that business and day, in the same transaction. Reports add up the shards.

## Consequences
- Repeated events are counted once.
- A one-year report reads at most 1,830 small documents.
- New metrics start from the day they are added, unless a backfill replays the facts.
