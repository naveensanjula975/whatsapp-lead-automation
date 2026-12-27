"""Firestore implementation of DocumentStore."""

from collections.abc import Callable, Sequence
from typing import Any

from google.api_core import exceptions as gexc
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.core.errors import InvalidInput
from app.platform.store import (
    ArrayUnion,
    Data,
    Document,
    DocumentExists,
    DocumentMissing,
    Filter,
    Increment,
    Page,
    Transaction,
    decode_cursor,
    encode_cursor,
)


def _encode(value: Any) -> Any:
    if isinstance(value, Increment):
        return firestore.Increment(value.amount)
    if isinstance(value, ArrayUnion):
        return firestore.ArrayUnion(list(value.values))
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_encode(v) for v in value]
    return value


class FirestoreStore:
    def __init__(self, client: firestore.Client) -> None:
        self.client = client

    def get(self, path: str) -> Data | None:
        snapshot = self.client.document(path).get()
        return snapshot.to_dict() if snapshot.exists else None

    def create(self, path: str, data: Data) -> None:
        try:
            self.client.document(path).create(_encode(data))
        except gexc.AlreadyExists as exc:
            raise DocumentExists(path) from exc

    def set(self, path: str, data: Data, *, merge: bool = False) -> None:
        self.client.document(path).set(_encode(data), merge=merge)

    def update(self, path: str, data: Data) -> None:
        try:
            self.client.document(path).update(_encode(data))
        except gexc.NotFound as exc:
            raise DocumentMissing(path) from exc

    def delete(self, path: str) -> None:
        self.client.document(path).delete()

    def _filtered(self, collection: str, filters: Sequence[Filter]) -> Any:
        query: Any = self.client.collection(collection)
        for condition in filters:
            op = "array-contains" if condition.op == "array_contains" else condition.op
            query = query.where(filter=FieldFilter(condition.field, op, condition.value))
        return query

    def query(
        self,
        collection: str,
        filters: Sequence[Filter] = (),
        *,
        order_by: str | None = None,
        descending: bool = False,
        limit: int = 50,
        cursor: str | None = None,
    ) -> Page:
        query = self._filtered(collection, filters)
        if order_by:
            direction = firestore.Query.DESCENDING if descending else firestore.Query.ASCENDING
            query = query.order_by(order_by, direction=direction)
        if cursor:
            anchor = self.client.collection(collection).document(decode_cursor(cursor)).get()
            if not anchor.exists:
                raise InvalidInput("Cursor is no longer valid")
            query = query.start_after(anchor)
        # Fetch one extra row to learn whether another page exists.
        rows = [Document(s.id, s.to_dict()) for s in query.limit(limit + 1).stream()]
        items = rows[:limit]
        return Page(items, encode_cursor(items[-1].id) if len(rows) > limit else None)

    def count(self, collection: str, filters: Sequence[Filter] = ()) -> int:
        result = self._filtered(collection, filters).count().get()
        return int(result[0][0].value)

    def run_transaction[R](self, work: Callable[[Transaction], R]) -> R:
        client = self.client

        @firestore.transactional
        def run(tx: Any) -> R:
            return work(_FirestoreTransaction(client, tx))

        try:
            return run(client.transaction())
        except gexc.AlreadyExists as exc:
            raise DocumentExists(str(exc)) from exc
        except gexc.NotFound as exc:
            raise DocumentMissing(str(exc)) from exc


class _FirestoreTransaction:
    def __init__(self, client: firestore.Client, tx: Any) -> None:
        self._client = client
        self._tx = tx

    def get(self, path: str) -> Data | None:
        snapshot = self._client.document(path).get(transaction=self._tx)
        return snapshot.to_dict() if snapshot.exists else None

    def create(self, path: str, data: Data) -> None:
        self._tx.create(self._client.document(path), _encode(data))

    def set(self, path: str, data: Data, *, merge: bool = False) -> None:
        self._tx.set(self._client.document(path), _encode(data), merge=merge)

    def update(self, path: str, data: Data) -> None:
        self._tx.update(self._client.document(path), _encode(data))

    def delete(self, path: str) -> None:
        self._tx.delete(self._client.document(path))
