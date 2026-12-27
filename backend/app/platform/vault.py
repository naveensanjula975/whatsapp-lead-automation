"""Encrypted storage for per-business integration credentials, using AES-256-GCM (ADR-0005)."""

import base64
import binascii
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.errors import AppError
from app.core.util import utc_now
from app.platform.store import DocumentStore, doc_path

COLLECTION = "integration_secrets"
_KEY_BYTES = 32
_NONCE_BYTES = 12


class CredentialCipher:
    """Encrypts with the first key and decrypts with any, so keys can be rotated.

    `context` is authenticated but not stored in the ciphertext. Decryption fails if a
    ciphertext is copied to another business or credential name.
    """

    def __init__(self, keys: list[bytes]) -> None:
        if not keys or any(len(k) != _KEY_BYTES for k in keys):
            raise ValueError("Credential encryption keys must each be 32 bytes")
        self._ciphers = [AESGCM(k) for k in keys]

    def encrypt(self, value: str, context: str) -> str:
        nonce = os.urandom(_NONCE_BYTES)
        sealed = self._ciphers[0].encrypt(nonce, value.encode(), context.encode())
        return base64.b64encode(nonce + sealed).decode()

    def decrypt(self, ciphertext: str, context: str) -> str:
        raw = base64.b64decode(ciphertext)
        nonce, sealed = raw[:_NONCE_BYTES], raw[_NONCE_BYTES:]
        for cipher in self._ciphers:
            try:
                return cipher.decrypt(nonce, sealed, context.encode()).decode()
            except InvalidTag:
                continue
        raise AppError("Stored credential cannot be decrypted", code="credential_unreadable")


def build_cipher(keys: str | None) -> CredentialCipher:
    if keys:
        try:
            decoded = [base64.b64decode(k.strip(), validate=True) for k in keys.split(",") if k.strip()]
        except binascii.Error as exc:
            raise ValueError("CREDENTIAL_ENCRYPTION_KEYS must be base64") from exc
        return CredentialCipher(decoded)
    # Development only: Settings refuses to start a deployed environment without real keys.
    return CredentialCipher([hashlib.sha256(b"leadflow-development-key").digest()])


class CredentialVault:
    """Firestore rules deny all client access to this collection."""

    def __init__(self, store: DocumentStore, cipher: CredentialCipher) -> None:
        self._store = store
        self._cipher = cipher

    @staticmethod
    def _path(business_id: str, name: str) -> str:
        return doc_path(COLLECTION, f"{business_id}_{name}")

    def put(self, business_id: str, name: str, value: str) -> None:
        path = self._path(business_id, name)
        self._store.set(
            path,
            {
                "business_id": business_id,
                "name": name,
                "ciphertext": self._cipher.encrypt(value, path),
                "updated_at": utc_now(),
            },
        )

    def get(self, business_id: str, name: str) -> str | None:
        path = self._path(business_id, name)
        data = self._store.get(path)
        return self._cipher.decrypt(data["ciphertext"], path) if data else None

    def delete(self, business_id: str, name: str) -> None:
        self._store.delete(self._path(business_id, name))
