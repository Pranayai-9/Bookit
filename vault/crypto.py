"""Sealed Vault Cryptography: Envelope Encryption (DEK/KEK), Lock States, and Crypto-Shredding."""
from __future__ import annotations

import os
import time
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from contracts.models import LockState


class VaultLockedError(PermissionError):
    """Raised when attempting to read or decrypt a LOCKED or REVOKED vault."""


class VaultScopeError(PermissionError):
    """Raised when a trip-scoped unlock attempts to access an out-of-scope field or trip."""


class EnvelopeKMS:
    """Simulates HSM/KMS KEK wrapping per-user DEKs (swap for Cloud KMS in prod)."""

    def __init__(self, kek_bytes: bytes) -> None:
        if len(kek_bytes) not in (16, 24, 32):
            raise ValueError("KEK must be 128, 192, or 256 bits.")
        self._kek = AESGCM(kek_bytes)

    def generate_wrapped_dek(self, user_id: str) -> bytes:
        dek = AESGCM.generate_key(bit_length=256)
        nonce = os.urandom(12)
        aad = f"dek-wrap:{user_id}".encode("utf-8")
        return nonce + self._kek.encrypt(nonce, dek, aad)

    def unwrap_dek(self, user_id: str, wrapped_blob: bytes) -> bytes:
        nonce, ct = wrapped_blob[:12], wrapped_blob[12:]
        aad = f"dek-wrap:{user_id}".encode("utf-8")
        return self._kek.decrypt(nonce, ct, aad)


class VaultCrypto:
    """Manages per-user DEK lifecycle, lock states, trip scoping, and AES-256-GCM."""

    def __init__(self, owner_id: str, dek_path: str, kms: EnvelopeKMS) -> None:
        self.owner_id = owner_id
        self.dek_path = dek_path
        self._kms = kms
        self._state: LockState = LockState.LOCKED
        self._aead: Optional[AESGCM] = None
        self._unlock_expires_at: float = 0.0
        self._active_trip_id: Optional[str] = None
        self._trip_scope: set[str] = set()

        os.makedirs(os.path.dirname(dek_path), exist_ok=True)
        if not os.path.exists(self.dek_path):
            with open(self.dek_path, "wb") as f:
                f.write(self._kms.generate_wrapped_dek(self.owner_id))

    @property
    def state(self) -> LockState:
        if self._state in (LockState.UNLOCKED_SESSION, LockState.UNLOCKED_FOR_TRIP):
            if time.time() > self._unlock_expires_at:
                self.lock()
        return self._state

    def unlock_session(self, ttl_s: int = 900) -> None:
        if self._state == LockState.REVOKED:
            raise VaultLockedError("Vault has been crypto-shredded / revoked.")
        self._load_dek()
        self._state = LockState.UNLOCKED_SESSION
        self._unlock_expires_at = time.time() + ttl_s
        self._active_trip_id = None
        self._trip_scope = set()

    def unlock_for_trip(self, trip_id: str, scope_fields: list[str], ttl_s: int = 600) -> None:
        if self._state == LockState.REVOKED:
            raise VaultLockedError("Vault has been crypto-shredded / revoked.")
        self._load_dek()
        self._state = LockState.UNLOCKED_FOR_TRIP
        self._unlock_expires_at = time.time() + ttl_s
        self._active_trip_id = trip_id
        self._trip_scope = set(scope_fields)

    def lock(self) -> None:
        self._aead = None
        self._unlock_expires_at = 0.0
        self._active_trip_id = None
        self._trip_scope = set()
        if self._state != LockState.REVOKED:
            self._state = LockState.LOCKED

    def crypto_shred(self) -> None:
        """Irreversibly destroy the per-user DEK (supports right to erasure & revocation)."""
        self.lock()
        self._state = LockState.REVOKED
        if os.path.exists(self.dek_path):
            size = os.path.getsize(self.dek_path)
            with open(self.dek_path, "wb") as f:
                f.write(os.urandom(max(size, 64)))
            os.remove(self.dek_path)

    def _load_dek(self) -> None:
        if not os.path.exists(self.dek_path):
            raise VaultLockedError("DEK missing — vault is shredded or uninitialized.")
        with open(self.dek_path, "rb") as f:
            dek = self._kms.unwrap_dek(self.owner_id, f.read())
        self._aead = AESGCM(dek)

    def check_access(self, field: Optional[str] = None, trip_id: Optional[str] = None) -> None:
        cur = self.state
        if cur == LockState.REVOKED:
            raise VaultLockedError("Vault is REVOKED.")
        if cur == LockState.LOCKED or self._aead is None:
            raise VaultLockedError("Vault is LOCKED. Unlock required before access.")
        if cur == LockState.UNLOCKED_FOR_TRIP:
            if trip_id is not None and trip_id != self._active_trip_id:
                raise VaultScopeError(
                    f"Trip '{trip_id}' does not match unlocked trip '{self._active_trip_id}'."
                )
            if field is not None and field not in self._trip_scope:
                raise VaultScopeError(
                    f"Field '{field}' is outside the unlocked trip scope {sorted(self._trip_scope)}."
                )

    def encrypt_bytes(self, plaintext: bytes, aad: bytes) -> tuple[bytes, bytes]:
        self.check_access()
        assert self._aead is not None
        nonce = os.urandom(12)
        return nonce, self._aead.encrypt(nonce, plaintext, aad)

    def decrypt_bytes(self, nonce: bytes, ciphertext: bytes, aad: bytes) -> bytes:
        self.check_access()
        assert self._aead is not None
        return self._aead.decrypt(nonce, ciphertext, aad)
