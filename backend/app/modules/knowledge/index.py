"""Vector-index port. Both implementations are scoped to one tenant by collection path."""

import math
from typing import Any, NamedTuple, Protocol

from app.platform.repository import TenantEntity, TenantRepository, plain
from app.platform.store import DocumentStore, Filter


class Chunk(TenantEntity):
    document_id: str
    title: str
    text: str
    position: int


class Match(NamedTuple):
    chunk: Chunk
    similarity: float


class VectorIndex(Protocol):
    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None: ...
    def search(self, business_id: str, vector: list[float], limit: int) -> list[Match]: ...
    def delete_document(self, business_id: str, document_id: str) -> None: ...


def cosine(a: list[float], b: list[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm if norm else 0.0


class BruteForceIndex:
    """Compares every chunk. Good for tests, the emulator and small knowledge bases."""

    MAX_CHUNKS = 2000

    def __init__(self, store: DocumentStore) -> None:
        self._store = store
        self._repo = TenantRepository(store, Chunk, "knowledge_chunks")

    def _encode(self, vector: list[float]) -> Any:
        return vector

    def add(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        for chunk, vector in zip(chunks, vectors, strict=True):
            data = {**plain(chunk), "embedding": self._encode(vector)}
            self._store.set(self._repo.path(chunk.business_id, chunk.id), data)

    def search(self, business_id: str, vector: list[float], limit: int) -> list[Match]:
        page = self._store.query(self._repo.collection(business_id), limit=self.MAX_CHUNKS)
        matches = [
            Match(Chunk.model_validate(d.data), cosine(vector, d.data["embedding"])) for d in page.items
        ]
        return sorted(matches, key=lambda m: m.similarity, reverse=True)[:limit]

    def delete_document(self, business_id: str, document_id: str) -> None:
        for chunk in self._repo.all(business_id, [Filter("document_id", "==", document_id)], maximum=100_000):
            self._repo.delete(business_id, chunk.id)


class FirestoreVectorIndex(BruteForceIndex):
    """Firestore nearest-neighbour search. Needs the vector index in docs/DATABASE.md."""

    def __init__(self, store: DocumentStore, client: Any) -> None:
        super().__init__(store)
        self._client = client

    def _encode(self, vector: list[float]) -> Any:
        from google.cloud.firestore_v1.vector import Vector

        return Vector(vector)

    def search(self, business_id: str, vector: list[float], limit: int) -> list[Match]:
        from google.cloud.firestore_v1.base_vector_query import DistanceMeasure

        query = self._client.collection(self._repo.collection(business_id)).find_nearest(
            vector_field="embedding", query_vector=self._encode(vector),
            distance_measure=DistanceMeasure.COSINE, limit=limit, distance_result_field="distance",
        )
        rows = [snapshot.to_dict() for snapshot in query.stream()]
        return [Match(Chunk.model_validate(row), 1 - float(row["distance"])) for row in rows]
