"""File-storage port plus upload validation."""

from datetime import timedelta
from typing import Any, Protocol

import google.auth
from google.auth.credentials import Signing
from google.auth.transport.requests import Request

from app.core.errors import InvalidInput

# Declared type -> leading bytes. The browser's content type alone is never trusted.
_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF-",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
}
_EXTENSIONS = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "text/csv": "csv",
    "video/mp4": "mp4",
}


def validate_upload(content: bytes, content_type: str, *, allowed: set[str], maximum: int) -> str:
    """Check size, type and signature. Returns the file extension to store."""
    if not content:
        raise InvalidInput("The file is empty")
    if len(content) > maximum:
        raise InvalidInput(f"The file is larger than {maximum // (1024 * 1024)} MB")
    if content_type not in allowed:
        raise InvalidInput("This file type is not supported")
    signatures = _SIGNATURES.get(content_type)
    if signatures and not content.startswith(signatures):
        raise InvalidInput("The file content does not match its type")
    if content_type == "image/webp" and content[8:12] != b"WEBP":
        raise InvalidInput("The file content does not match its type")
    if content_type == "video/mp4" and content[4:8] != b"ftyp":
        raise InvalidInput("The file content does not match its type")
    if content_type == "text/csv" and b"\x00" in content:
        raise InvalidInput("The file is not a text CSV")
    return _EXTENSIONS.get(content_type, "bin")


class FileStorage(Protocol):
    def save(self, path: str, content: bytes, content_type: str) -> None: ...
    def read(self, path: str) -> bytes: ...
    def delete_prefix(self, prefix: str) -> None: ...
    def signed_url(self, path: str, *, minutes: int = 15) -> str: ...


class MemoryFiles:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def save(self, path: str, content: bytes, content_type: str) -> None:
        self.files[path] = content

    def read(self, path: str) -> bytes:
        return self.files[path]

    def delete_prefix(self, prefix: str) -> None:
        self.files = {k: v for k, v in self.files.items() if not k.startswith(prefix)}

    def signed_url(self, path: str, *, minutes: int = 15) -> str:
        return f"https://files.invalid/{path}"


class FirebaseFiles:
    """`emulator_host` is set only locally, where URL signing is not available."""

    def __init__(self, bucket: Any, emulator_host: str | None = None) -> None:
        self._bucket = bucket
        self._emulator_host = emulator_host

    def save(self, path: str, content: bytes, content_type: str) -> None:
        self._bucket.blob(path).upload_from_string(content, content_type=content_type)

    def read(self, path: str) -> bytes:
        return bytes(self._bucket.blob(path).download_as_bytes())

    def delete_prefix(self, prefix: str) -> None:
        for blob in self._bucket.list_blobs(prefix=prefix):
            blob.delete()

    def signed_url(self, path: str, *, minutes: int = 15) -> str:
        blob = self._bucket.blob(path)
        if self._emulator_host:
            # In Docker the emulator has an internal host name that the user's browser cannot reach.
            return f"http://localhost:9199/{self._bucket.name}/{path}"
        credentials: Any  # Only some credential types have the attributes used below.
        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        extra: dict[str, Any] = {}
        if not isinstance(credentials, Signing):
            # Cloud Run has no private key, so IAM signs instead. The service account needs
            # the Service Account Token Creator role on itself.
            credentials.refresh(Request())
            extra = {
                "service_account_email": credentials.service_account_email, "access_token": credentials.token,
            }
        return str(
            blob.generate_signed_url(
                version="v4", expiration=timedelta(minutes=minutes), method="GET", **extra
            )
        )
