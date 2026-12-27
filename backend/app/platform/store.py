"""Document-store port. Business code depends on this, never on Firestore directly (ADR-0002)."""

import base64
import binascii
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, NamedTuple, Protocol

from app.core.errors import InvalidInput

type Op = Literal["==", "!=", "<", "<=", ">", ">=", "in", "array_contains"]
type Data = dict[str, Any]

_SAFE_ID = re.compile(r"^[A-Za-z0-9_.:@+=-]{1,200}$")


class DocumentExists(Exception):
    pass


class DocumentMissing(Exception):
    pass


@dataclass(frozen=True)
class Increment:
    amount: int | float


@dataclass(frozen=True)
class ArrayUnion:
    values: Sequence[Any]


class Filter(NamedTuple):
    field: str
    op: Op
    value: Any


class Document(NamedTuple):
    id: str
    data: Data


@dataclass
class Page:
    items: list[Document] = field(default_factory=list)
    next_cursor: str | None = None


class Transaction(Protocol):
    """All reads must happen before the first write, as Firestore requires."""

    def get(self, path: str) -> Data | None: ...
    def create(self, path: str, data: Data) -> None: ...
    def set(self, path: str, data: Data, *, merge: bool = False) -> None: ...
    def update(self, path: str, data: Data) -> None: ...
    def delete(self, path: str) -> None: ...


class DocumentStore(Protocol):
    def get(self, path: str) -> Data | None: ...
    def create(self, path: str, data: Data) -> None:
        """Raise DocumentExists if the document is already there."""
        ...

    def set(self, path: str, data: Data, *, merge: bool = False) -> None: ...
    def update(self, path: str, data: Data) -> None:
        """Update top-level or dotted fields. Raise DocumentMissing if absent."""
        ...

    def delete(self, path: str) -> None: ...
    def query(
        self,
        collection: str,
        filters: Sequence[Filter] = (),
        *,
        order_by: str | None = None,
        descending: bool = False,
        limit: int = 50,
        cursor: str | None = None,
    ) -> Page: ...
    def count(self, collection: str, filters: Sequence[Filter] = ()) -> int: ...
    def run_transaction[R](self, work: Callable[[Transaction], R]) -> R: ...


def doc_path(collection: str, doc_id: str) -> str:
    """Join a collection and an id, rejecting ids that could escape the collection."""
    if not _SAFE_ID.match(doc_id) or doc_id in (".", ".."):
        raise InvalidInput("Invalid identifier")
    return f"{collection}/{doc_id}"


def encode_cursor(doc_id: str) -> str:
    return base64.urlsafe_b64encode(doc_id.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> str:
    try:
        doc_id = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise InvalidInput("Invalid cursor") from exc
    if not _SAFE_ID.match(doc_id):
        raise InvalidInput("Invalid cursor")
    return doc_id
