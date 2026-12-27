"""In-memory DocumentStore for fast tests. Mirrors the Firestore semantics the app relies on."""

import copy
import threading
from collections.abc import Callable, Sequence
from typing import Any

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


def _resolve(current: Any, value: Any) -> Any:
    if isinstance(value, Increment):
        return (current or 0) + value.amount
    if isinstance(value, ArrayUnion):
        base = list(current or [])
        return base + [v for v in value.values if v not in base]
    if isinstance(value, dict):
        return {k: _resolve(None, v) for k, v in value.items()}
    return copy.deepcopy(value)


def _merge(target: Data, changes: Data) -> None:
    for key, value in changes.items():
        if isinstance(value, dict) and value:
            existing = target.get(key)
            target[key] = existing if isinstance(existing, dict) else {}
            _merge(target[key], value)
        else:
            target[key] = _resolve(target.get(key), value)


def _lookup(data: Data, path: str) -> Any:
    current: Any = data
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _matches(data: Data, condition: Filter) -> bool:
    actual = _lookup(data, condition.field)
    expected = condition.value
    match condition.op:
        case "==":
            return bool(actual == expected)
        case "!=":
            return actual is not None and actual != expected
        case "in":
            return actual in expected
        case "array_contains":
            return isinstance(actual, list) and expected in actual
    # Firestore only compares values of the same type.
    if actual is None:
        return False
    match condition.op:
        case "<":
            return bool(actual < expected)
        case "<=":
            return bool(actual <= expected)
        case ">":
            return bool(actual > expected)
        case _:
            return bool(actual >= expected)


class MemoryStore:
    def __init__(self) -> None:
        self._docs: dict[str, Data] = {}
        self._lock = threading.RLock()

    def get(self, path: str) -> Data | None:
        with self._lock:
            found = self._docs.get(path)
            return copy.deepcopy(found) if found is not None else None

    def create(self, path: str, data: Data) -> None:
        with self._lock:
            if path in self._docs:
                raise DocumentExists(path)
            self._docs[path] = _resolve(None, data)

    def set(self, path: str, data: Data, *, merge: bool = False) -> None:
        with self._lock:
            if merge:
                _merge(self._docs.setdefault(path, {}), data)
            else:
                self._docs[path] = _resolve(None, data)

    def update(self, path: str, data: Data) -> None:
        with self._lock:
            if path not in self._docs:
                raise DocumentMissing(path)
            for key, value in data.items():
                target = self._docs[path]
                *parents, leaf = key.split(".")
                for part in parents:
                    target = target.setdefault(part, {})
                target[leaf] = _resolve(target.get(leaf), value)

    def delete(self, path: str) -> None:
        with self._lock:
            self._docs.pop(path, None)

    def _select(self, collection: str, filters: Sequence[Filter]) -> list[Document]:
        prefix = f"{collection}/"
        return [
            Document(path[len(prefix) :], copy.deepcopy(data))
            for path, data in self._docs.items()
            if path.startswith(prefix)
            and "/" not in path[len(prefix) :]
            and all(_matches(data, f) for f in filters)
        ]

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
        with self._lock:
            rows = self._select(collection, filters)
        if order_by:
            # Like Firestore, documents without the ordered field are left out.
            rows = [r for r in rows if _lookup(r.data, order_by) is not None]
            rows.sort(key=lambda r: (_lookup(r.data, order_by), r.id), reverse=descending)
        else:
            rows.sort(key=lambda r: r.id)
        if cursor:
            ids = [r.id for r in rows]
            start = decode_cursor(cursor)
            if start not in ids:
                raise InvalidInput("Cursor is no longer valid")
            rows = rows[ids.index(start) + 1 :]
        items = rows[:limit]
        more = len(rows) > limit
        return Page(items, encode_cursor(items[-1].id) if more and items else None)

    def count(self, collection: str, filters: Sequence[Filter] = ()) -> int:
        with self._lock:
            return len(self._select(collection, filters))

    def run_transaction[R](self, work: Callable[[Transaction], R]) -> R:
        with self._lock:
            tx = _MemoryTransaction(self)
            snapshot = copy.deepcopy(self._docs)
            try:
                result = work(tx)
                tx.commit()
            except BaseException:
                self._docs = snapshot
                raise
            return result


class _MemoryTransaction:
    def __init__(self, store: MemoryStore) -> None:
        self._store = store
        self._writes: list[Callable[[], None]] = []

    def get(self, path: str) -> Data | None:
        if self._writes:
            raise RuntimeError("Transactions must read before they write")
        return self._store.get(path)

    def create(self, path: str, data: Data) -> None:
        self._writes.append(lambda: self._store.create(path, data))

    def set(self, path: str, data: Data, *, merge: bool = False) -> None:
        self._writes.append(lambda: self._store.set(path, data, merge=merge))

    def update(self, path: str, data: Data) -> None:
        self._writes.append(lambda: self._store.update(path, data))

    def delete(self, path: str) -> None:
        self._writes.append(lambda: self._store.delete(path))

    def commit(self) -> None:
        for write in self._writes:
            write()
