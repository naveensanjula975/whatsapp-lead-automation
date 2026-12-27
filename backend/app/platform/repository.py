"""Typed repositories. Tenant repositories cannot be used without a business id."""

from collections.abc import Sequence
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import AnyUrl, BaseModel, ConfigDict, Field

from app.core.errors import NotFound
from app.core.util import new_id, utc_now
from app.platform.store import Data, DocumentMissing, DocumentStore, Filter, doc_path


# `TenantRepository.list` hides the builtin inside the class body, so signatures use this alias.
type Rows[T] = list[T]


class Entity(BaseModel):
    # Validation errors reach logs and error monitoring, so they must not quote stored values.
    model_config = ConfigDict(extra="ignore", hide_input_in_errors=True)

    id: str = Field(default_factory=new_id)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class TenantEntity(Entity):
    business_id: str


class ListPage[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None


def plain(value: Any) -> Any:
    """Convert models and enums into values a document store can hold."""
    if isinstance(value, BaseModel):
        return plain(value.model_dump(mode="python"))
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, AnyUrl):
        return str(value)
    if isinstance(value, dict):
        return {str(plain(k)): plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [plain(v) for v in value]
    return value


class TenantRepository[T: TenantEntity]:
    """Documents under `businesses/{business_id}/{name}`: isolation follows from the path."""

    def __init__(self, store: DocumentStore, model: type[T], name: str) -> None:
        self.store = store
        self.model = model
        self.name = name

    def collection(self, business_id: str) -> str:
        return f"{doc_path('businesses', business_id)}/{self.name}"

    def path(self, business_id: str, doc_id: str) -> str:
        return doc_path(self.collection(business_id), doc_id)

    def parse(self, data: Data) -> T:
        return self.model.model_validate(data)

    def find(self, business_id: str, doc_id: str) -> T | None:
        data = self.store.get(self.path(business_id, doc_id))
        return self.parse(data) if data else None

    def get(self, business_id: str, doc_id: str) -> T:
        found = self.find(business_id, doc_id)
        if found is None:
            raise NotFound(f"{self.model.__name__} not found")
        return found

    def create(self, entity: T) -> T:
        self.store.create(self.path(entity.business_id, entity.id), plain(entity))
        return entity

    def patch(self, business_id: str, doc_id: str, changes: Data) -> None:
        try:
            self.store.update(
                self.path(business_id, doc_id), {**plain(changes), "updated_at": utc_now()}
            )
        except DocumentMissing as exc:
            raise NotFound(f"{self.model.__name__} not found") from exc

    def delete(self, business_id: str, doc_id: str) -> None:
        self.store.delete(self.path(business_id, doc_id))

    def list(
        self,
        business_id: str,
        filters: Sequence[Filter] = (),
        *,
        order_by: str | None = "created_at",
        descending: bool = True,
        limit: int = 50,
        cursor: str | None = None,
    ) -> ListPage[T]:
        page = self.store.query(
            self.collection(business_id),
            filters,
            order_by=order_by,
            descending=descending,
            limit=limit,
            cursor=cursor,
        )
        return ListPage(items=[self.parse(d.data) for d in page.items], next_cursor=page.next_cursor)

    def all(
        self, business_id: str, filters: Sequence[Filter] = (), *, maximum: int = 5000
    ) -> Rows[T]:
        """Read every match in pages, up to a hard ceiling that protects memory and cost."""
        rows: list[T] = []
        cursor: str | None = None
        while len(rows) < maximum:
            page = self.list(
                business_id, filters, order_by=None, limit=min(300, maximum - len(rows)), cursor=cursor
            )
            rows.extend(page.items)
            cursor = page.next_cursor
            if not cursor:
                break
        return rows

    def count(self, business_id: str, filters: Sequence[Filter] = ()) -> int:
        return self.store.count(self.collection(business_id), filters)
