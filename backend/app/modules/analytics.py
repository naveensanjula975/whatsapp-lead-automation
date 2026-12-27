"""Analytics built from stored events.

Each fact is written once under a deterministic id. The same transaction updates a daily
rollup, so a retried task can never count a fact twice (ADR-0006).
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from app.core.errors import InvalidInput
from app.core.util import Clock, stable_id
from app.modules.businesses.service import BusinessService
from app.platform.store import DocumentExists, DocumentStore, Filter, Increment, Transaction, doc_path

# Firestore sustains roughly one write per second per document, so each day is spread over shards.
SHARDS = 5
MAX_RANGE_DAYS = 366


class DayPoint(BaseModel):
    date: str
    counters: dict[str, float]


class AnalyticsReport(BaseModel):
    start: str
    end: str
    # Everything stored now, whatever the date range.
    all_leads: int = 0
    all_conversations: int = 0
    totals: dict[str, float]
    days: list[DayPoint]
    by_source: dict[str, dict[str, float]]
    by_ad: dict[str, dict[str, float]]
    by_agent: dict[str, dict[str, float]]
    # None means there is not enough data, which the UI shows as "Unavailable".
    conversion_rate: float | None = None
    average_response_seconds: float | None = None
    delivery_success_rate: float | None = None
    estimated_ai_cost_usd: float | None = None
    funnel: list[dict[str, Any]] = Field(default_factory=list)


def ratio(numerator: float, denominator: float) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


class AnalyticsService:
    def __init__(self, store: DocumentStore, businesses: BusinessService, clock: Clock) -> None:
        self._store = store
        self._businesses = businesses
        self._now = clock

    def record(
        self, business_id: str, key: str, counters: dict[str, float], *, at: datetime | None = None,
        source: str | None = None, ad_id: str | None = None, agent: str | None = None,
    ) -> bool:
        """Store one fact and roll it up. Returns False if `key` was already recorded."""
        moment = at or self._now()
        day = self._businesses.get(business_id).local(moment).date().isoformat()
        event_id = stable_id("event", key)
        base = doc_path("businesses", business_id)
        shard = int(event_id[:8], 16) % SHARDS
        increments = {k: Increment(v) for k, v in counters.items()}
        rollup: dict[str, Any] = {
            "business_id": business_id, "date": day, "shard": shard, "counters": increments,
        }
        for dimension, value in (("by_source", source), ("by_ad", ad_id), ("by_agent", agent)):
            if value:
                rollup[dimension] = {value: dict(increments)}

        def write(tx: Transaction) -> None:
            tx.create(
                f"{base}/events/{event_id}",
                {
                    "id": event_id, "business_id": business_id, "date": day, "occurred_at": moment,
                    "counters": counters, "source": source, "ad_id": ad_id, "agent": agent,
                },
            )
            tx.set(f"{base}/daily_stats/{day}_{shard}", rollup, merge=True)

        try:
            self._store.run_transaction(write)
        except DocumentExists:
            return False
        return True

    def report(self, business_id: str, start: date, end: date) -> AnalyticsReport:
        if end < start:
            raise InvalidInput("The end date must not be before the start date")
        span = (end - start).days + 1
        if span > MAX_RANGE_DAYS:
            raise InvalidInput(f"Choose a range of up to {MAX_RANGE_DAYS} days")

        collection = f"{doc_path('businesses', business_id)}/daily_stats"
        filters = [Filter("date", ">=", start.isoformat()), Filter("date", "<=", end.isoformat())]
        totals: dict[str, float] = defaultdict(float)
        days: dict[str, dict[str, float]] = {
            (start + timedelta(days=n)).isoformat(): defaultdict(float) for n in range(span)
        }
        dimensions: dict[str, dict[str, dict[str, float]]] = {
            name: defaultdict(lambda: defaultdict(float)) for name in ("by_source", "by_ad", "by_agent")
        }
        cursor: str | None = None
        while True:
            page = self._store.query(collection, filters, order_by="date", limit=300, cursor=cursor)
            for row in page.items:
                for metric, value in row.data.get("counters", {}).items():
                    totals[metric] += value
                    days[row.data["date"]][metric] += value
                for name, groups in dimensions.items():
                    for group, metrics in row.data.get(name, {}).items():
                        for metric, value in metrics.items():
                            groups[group][metric] += value
            cursor = page.next_cursor
            if not cursor:
                break

        finished = totals["messages_delivered"] + totals["messages_failed"]
        priced = totals["ai_cost_micros"] > 0
        return AnalyticsReport(
            start=start.isoformat(),
            end=end.isoformat(),
            all_leads=self._store.count(f"{doc_path('businesses', business_id)}/leads"),
            all_conversations=self._store.count(f"{doc_path('businesses', business_id)}/conversations"),
            totals=dict(totals),
            days=[DayPoint(date=d, counters=dict(c)) for d, c in days.items()],
            by_source={k: dict(v) for k, v in dimensions["by_source"].items()},
            by_ad={k: dict(v) for k, v in dimensions["by_ad"].items()},
            by_agent={k: dict(v) for k, v in dimensions["by_agent"].items()},
            conversion_rate=ratio(totals["leads_converted"], totals["leads_new"]),
            average_response_seconds=ratio(totals["response_seconds"], totals["responses"]),
            delivery_success_rate=ratio(totals["messages_delivered"], finished),
            estimated_ai_cost_usd=round(totals["ai_cost_micros"] / 1_000_000, 4) if priced else None,
            funnel=[
                {"stage": label, "count": totals[metric]}
                for label, metric in (
                    ("New", "leads_new"), ("Qualified", "leads_qualified"), ("Converted", "leads_converted"),
                )
            ],
        )
