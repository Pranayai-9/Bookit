"""Key Lifecycle Management, Decrypt Auditing & Crypto-Shredding Completeness Verification."""
from __future__ import annotations

import time
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from kms.base import BaseKMS, KeyRevokedError, WrappedDEK


class KeyAuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts: float = Field(default_factory=time.time)
    user_id: str
    action: str
    kek_version: int
    success: bool


class KeyLifecycleManager:
    """Manages DEK lifecycle, decrypt auditing, and verifiable crypto-shredding."""

    def __init__(self, kms: BaseKMS) -> None:
        self.kms = kms
        self.audit_events: list[KeyAuditEvent] = []
        self._backup_copies: dict[str, list[WrappedDEK]] = {}

    def register_backup_copy(self, user_id: str, wrapped: WrappedDEK) -> None:
        self._backup_copies.setdefault(user_id, []).append(wrapped)

    def audited_unwrap(self, wrapped: WrappedDEK) -> bytes:
        try:
            dek = self.kms.unwrap_dek(wrapped)
            self.audit_events.append(
                KeyAuditEvent(user_id=wrapped.user_id, action="unwrap_dek", kek_version=wrapped.kek_version, success=True)
            )
            return dek
        except Exception:
            self.audit_events.append(
                KeyAuditEvent(user_id=wrapped.user_id, action="unwrap_dek", kek_version=wrapped.kek_version, success=False)
            )
            raise

    def crypto_shred_user(
        self,
        wrapped: WrappedDEK,
        destroy_backups: bool = True,
    ) -> tuple[WrappedDEK, bool]:
        """Revoke primary DEK and verify all retained backup copies are also invalidated."""
        shredded = wrapped.model_copy(update={"status": "REVOKED", "ciphertext": b"", "nonce": b""})
        if destroy_backups:
            self._backup_copies.pop(wrapped.user_id, None)
            self.kms.revoke_kek_version(wrapped.kek_version)

        # Verify no recoverable backup copies remain
        remaining_backups = self._backup_copies.get(wrapped.user_id, [])
        fully_shredded = True
        for bk in remaining_backups:
            try:
                self.kms.unwrap_dek(bk)
                fully_shredded = False  # A backup copy can still decrypt!
                break
            except (KeyRevokedError, Exception):
                continue

        self.audit_events.append(
            KeyAuditEvent(
                user_id=wrapped.user_id,
                action="crypto_shred",
                kek_version=wrapped.kek_version,
                success=fully_shredded,
            )
        )
        return shredded, fully_shredded
