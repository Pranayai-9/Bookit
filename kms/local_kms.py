"""Local Development KMS Adapter supporting multi-version KEKs, rotation, revocation & outage simulation."""
from __future__ import annotations

import hashlib
import hmac
import os
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kms.base import BaseKMS, KeyRevokedError, KMSUnavailableError, WrappedDEK


class LocalEnvelopeKMS(BaseKMS):
    """Local AES-256-GCM KEK manager for dev/testing; never persists plaintext DEKs."""

    def __init__(self, initial_kek: Optional[bytes] = None, key_id: str = "local-kek") -> None:
        self.key_id = key_id
        self.available: bool = True
        self._keks: dict[int, bytes] = {1: initial_kek or os.urandom(32)}
        self._revoked_versions: set[int] = set()
        self._active_version: int = 1
        self._checkpoint_key: bytes = os.environ.get(
            "BOOKIT_AUDIT_CHECKPOINT_KEY",
            "dev-kms-checkpoint-signing-key",
        ).encode("utf-8")

    def _require_available(self) -> None:
        if not self.available:
            raise KMSUnavailableError("LocalEnvelopeKMS simulated outage.")

    def current_kek_version(self) -> int:
        return self._active_version

    def wrap_dek(self, user_id: str, dek: bytes) -> WrappedDEK:
        self._require_available()
        ver = self._active_version
        if ver in self._revoked_versions:
            raise KeyRevokedError(f"KEK version {ver} is revoked.")
        aead = AESGCM(self._keks[ver])
        nonce = os.urandom(12)
        aad = f"dek-wrap:{user_id}:v{ver}".encode("utf-8")
        ct = aead.encrypt(nonce, dek, aad)
        return WrappedDEK(
            user_id=user_id,
            key_id=self.key_id,
            kek_version=ver,
            nonce=nonce,
            ciphertext=ct,
            status="ACTIVE",
        )

    def unwrap_dek(self, wrapped: WrappedDEK) -> bytes:
        self._require_available()
        if wrapped.status == "REVOKED" or wrapped.kek_version in self._revoked_versions:
            raise KeyRevokedError(f"Key for user '{wrapped.user_id}' (v{wrapped.kek_version}) is revoked.")
        kek = self._keks.get(wrapped.kek_version)
        if kek is None:
            raise KMSUnavailableError(f"KEK version {wrapped.kek_version} not found.")
        aead = AESGCM(kek)
        aad = f"dek-wrap:{wrapped.user_id}:v{wrapped.kek_version}".encode("utf-8")
        return aead.decrypt(wrapped.nonce, wrapped.ciphertext, aad)

    def rotate_kek(self) -> int:
        self._require_available()
        new_ver = max(self._keks.keys()) + 1
        self._keks[new_ver] = os.urandom(32)
        self._active_version = new_ver
        return new_ver

    def revoke_kek_version(self, version: int) -> None:
        self._revoked_versions.add(version)
        self._keks.pop(version, None)

    def sign_checkpoint(self, checkpoint_hash: str) -> str:
        self._require_available()
        return hmac.new(self._checkpoint_key, checkpoint_hash.encode("utf-8"), hashlib.sha256).hexdigest()

    def verify_checkpoint(self, checkpoint_hash: str, signature_hex: str) -> bool:
        expected = hmac.new(self._checkpoint_key, checkpoint_hash.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_hex)
