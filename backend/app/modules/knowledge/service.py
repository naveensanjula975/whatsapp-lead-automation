"""Knowledge documents: intake, extraction, chunking, embedding and retrieval."""

import csv
import io
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.core.errors import AppError, InvalidInput
from app.core.util import Clock, new_id, stable_id
from app.modules.ai.provider import Embedder
from app.modules.audit import AuditLog
from app.modules.billing.service import BillingService, Metric
from app.modules.businesses.service import BusinessService
from app.modules.identity.models import TenantContext
from app.modules.knowledge.fetch import check_url, fetch_page
from app.modules.knowledge.index import Chunk, Match, VectorIndex
from app.platform.files import FileStorage, validate_upload
from app.platform.queue import TaskQueue
from app.platform.repository import ListPage, Rows, TenantEntity, TenantRepository
from app.platform.store import DocumentStore

CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150
MAX_TEXT_CHARS = 400_000
MAX_PDF_PAGES = 300
MIN_SIMILARITY = 0.15
EMBED_BATCH = 64
UPLOAD_TYPES = {"application/pdf", "text/csv"}


class KnowledgeDocument(TenantEntity):
    title: str
    kind: Literal["text", "faq", "pdf", "csv", "website"]
    status: Literal["processing", "ready", "failed"] = "processing"
    source_url: str | None = None
    storage_path: str
    size_bytes: int = 0
    chunk_count: int = 0
    error: str | None = None


class TextKnowledge(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=100_000)
    kind: Literal["text", "faq"] = "text"


class WebsiteKnowledge(BaseModel):
    url: HttpUrl


def split_text(text: str) -> list[str]:
    """Pack paragraphs into chunks, cutting only paragraphs that are too long by themselves."""
    pieces: list[str] = []
    for paragraph in (p.strip() for p in text.replace("\r\n", "\n").split("\n")):
        if not paragraph:
            continue
        step = CHUNK_CHARS - CHUNK_OVERLAP
        if len(paragraph) <= CHUNK_CHARS:
            pieces.append(paragraph)
        else:
            pieces.extend(paragraph[i : i + CHUNK_CHARS] for i in range(0, len(paragraph), step))
    chunks: list[str] = []
    for piece in pieces:
        if chunks and len(chunks[-1]) + len(piece) + 1 <= CHUNK_CHARS:
            chunks[-1] = f"{chunks[-1]}\n{piece}"
        else:
            chunks.append(piece)
    return chunks


def extract_pdf(content: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise InvalidInput("Remove the PDF's password before uploading it")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise InvalidInput(f"PDFs can have up to {MAX_PDF_PAGES} pages")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PyPdfError, ValueError, KeyError) as exc:
        raise InvalidInput("The PDF could not be read") from exc
    if not text.strip():
        raise InvalidInput("The PDF has no readable text. Scanned pages are not supported.")
    return text


def extract_csv(content: bytes) -> str:
    """Turn each row into `column: value` text, so a row still makes sense by itself."""
    try:
        rows = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        lines = ["; ".join(f"{k}: {v}" for k, v in row.items() if k and v) for row in rows]
    except (UnicodeDecodeError, csv.Error) as exc:
        raise InvalidInput("Save the CSV as UTF-8 and try again") from exc
    return "\n".join(line for line in lines if line)


class KnowledgeService:
    def __init__(
        self, store: DocumentStore, queue: TaskQueue, files: FileStorage, embedder: Embedder,
        index: VectorIndex, businesses: BusinessService, billing: BillingService, audit: AuditLog,
        clock: Clock, max_upload_bytes: int,
    ) -> None:
        self._queue = queue
        self._files = files
        self._embedder = embedder
        self._index = index
        self._businesses = businesses
        self._billing = billing
        self._audit = audit
        self._now = clock
        self._max_upload = max_upload_bytes
        self.documents = TenantRepository(store, KnowledgeDocument, "knowledge_documents")

    def storage_used(self, business_id: str) -> int:
        return sum(d.size_bytes for d in self.documents.all(business_id))

    def list(self, business_id: str, cursor: str | None) -> ListPage[KnowledgeDocument]:
        return self.documents.list(business_id, cursor=cursor)

    def _add(
        self, ctx: TenantContext, *, title: str, kind: Literal["text", "faq", "pdf", "csv", "website"],
        content: bytes, content_type: str, extension: str, source_url: str | None = None,
    ) -> KnowledgeDocument:
        self._billing.require_capacity(
            ctx.business_id, Metric.KNOWLEDGE_BYTES, self.storage_used(ctx.business_id), len(content)
        )
        document_id = new_id()
        path = f"businesses/{ctx.business_id}/knowledge/{document_id}.{extension}"
        if content:
            self._files.save(path, content, content_type)
        document = self.documents.create(
            KnowledgeDocument(
                id=document_id, business_id=ctx.business_id, title=title, kind=kind, source_url=source_url,
                storage_path=path, size_bytes=len(content), created_at=self._now(),
            )
        )
        self._queue.enqueue(
            "knowledge.process", {"business_id": ctx.business_id, "document_id": document_id}
        )
        self._audit.record(ctx.business_id, ctx.uid, "knowledge.added", document_id, {"kind": kind})
        return document

    def add_text(self, ctx: TenantContext, request: TextKnowledge) -> KnowledgeDocument:
        return self._add(
            ctx, title=request.title, kind=request.kind, content=request.text.encode(),
            content_type="text/plain; charset=utf-8", extension="txt",
        )

    def add_file(self, ctx: TenantContext, filename: str, content: bytes, content_type: str) -> KnowledgeDocument:
        extension = validate_upload(content, content_type, allowed=UPLOAD_TYPES, maximum=self._max_upload)
        return self._add(
            ctx, title=filename[:200] or "Untitled", kind="pdf" if extension == "pdf" else "csv",
            content=content, content_type=content_type, extension=extension,
        )

    def add_website(self, ctx: TenantContext, request: WebsiteKnowledge) -> KnowledgeDocument:
        self._billing.require_feature(ctx.business_id, "website_import")
        url = str(request.url)
        host, _ = check_url(url)
        return self._add(
            ctx, title=host, kind="website", content=b"", content_type="text/plain", extension="txt",
            source_url=url,
        )

    def delete(self, ctx: TenantContext, document_id: str) -> None:
        document = self.documents.get(ctx.business_id, document_id)
        self._index.delete_document(ctx.business_id, document_id)
        self._files.delete_prefix(document.storage_path)
        self.documents.delete(ctx.business_id, document_id)
        self._businesses.bump_knowledge(ctx.business_id)
        self._audit.record(ctx.business_id, ctx.uid, "knowledge.deleted", document_id)

    def process(self, business_id: str, document_id: str) -> None:
        """Extract, split and embed. Chunk ids are deterministic, so a retry replaces its own work."""
        document = self.documents.find(business_id, document_id)
        if not document or document.status == "ready":
            return
        try:
            title, text = self._extract(document)
        except AppError as exc:
            self.fail(business_id, document_id, exc.message)
            return
        chunks = [
            Chunk(
                id=stable_id("chunk", document_id, str(position)), business_id=business_id,
                document_id=document_id, title=title, text=part, position=position, created_at=self._now(),
            )
            for position, part in enumerate(split_text(text[:MAX_TEXT_CHARS]))
        ]
        if not chunks:
            self.fail(business_id, document_id, "No text was found")
            return
        tokens = 0
        for start in range(0, len(chunks), EMBED_BATCH):
            batch = chunks[start : start + EMBED_BATCH]
            result = self._embedder.embed([c.text for c in batch])
            tokens += result.tokens
            self._index.add(batch, result.vectors)
        self._billing.meter(business_id, Metric.MONTHLY_AI_TOKENS, tokens)
        self.documents.patch(
            business_id, document_id,
            {
                "status": "ready", "title": title, "chunk_count": len(chunks), "error": None,
                "size_bytes": document.size_bytes or len(text.encode()),
            },
        )
        self._businesses.bump_knowledge(business_id)

    def _extract(self, document: KnowledgeDocument) -> tuple[str, str]:
        if document.kind == "website":
            title, text = fetch_page(document.source_url or "")
            return title[:200] or document.title, text
        content = self._files.read(document.storage_path)
        if document.kind == "pdf":
            return document.title, extract_pdf(content)
        if document.kind == "csv":
            return document.title, extract_csv(content)
        return document.title, content.decode("utf-8")

    def fail(self, business_id: str, document_id: str, reason: str) -> None:
        self.documents.patch(business_id, document_id, {"status": "failed", "error": reason[:300]})

    def search(self, business_id: str, query: str, limit: int = 5) -> Rows[Match]:
        if not query.strip():
            return []
        result = self._embedder.embed([query[:2000]])
        matches = self._index.search(business_id, result.vectors[0], limit)
        return [m for m in matches if m.similarity >= MIN_SIMILARITY]
