# ADR-0001: Modular monolith with synchronous services

**Status:** accepted

## Context
The product has many connected features and a small team. The same rules, such as consent and plan limits, apply to API requests and background work.

## Decision
Use one Python codebase, split into modules, that runs as API, worker and scheduler. Services are synchronous. FastAPI runs them in its thread pool, and Celery calls them directly. A single Celery task, `leadflow.run`, dispatches to named handlers that know nothing about Celery.

## Consequences
- Rules exist once, and tests can run the whole flow in one process without a broker.
- API concurrency is limited by the thread pool, so scaling means more instances.
- Modules can be extracted later, because they meet only through services and events.
