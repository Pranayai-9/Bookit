"""Cloud Key Management Abstraction (Envelope Encryption, Rotation & Audit Checkpoints)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel, ConfigDict


class KMSError(RuntimeError):
    """Base KMS error."""


class KMSUnavailableError(KMSError):
    """Raised when KMS is unreachable or unconfigured."""


class KeyRevokedError(PermissionError):
    """Raised when attempting to use a revoked KEK or DEK."""


class WrappedDEK(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    key_id: str
    kek_version: int
    nonce: bytes
    ciphertext: bytes
    status: Literal["ACTIVE", "ROTATING", "REVOKED"] = "ACTIVE"


class BaseKMS(ABC):
    """Abstract Key Management Service for KEK wrapping, rotation, revocation & checkpoint signing."""

    @abstractmethod
    def current_kek_version(self) -> int:
        """Return active KEK version."""

    @abstractmethod
    def wrap_dek(self, user_id: str, dek: bytes) -> WrappedDEK:
        """Wrap a per-user DEK under the active KEK with identity AAD."""

    @abstractmethod
    def unwrap_dek(self, wrapped: WrappedDEK) -> bytes:
        """Unwrap a DEK using the KEK version recorded in WrappedDEK."""

    @abstractmethod
    def rotate_kek(self) -> int:
        """Create a new active KEK version while retaining older versions for decryption."""

    @abstractmethod
    def revoke_kek_version(self, version: int) -> None:
        """Revoke a specific KEK version so it can no longer unwrap DEKs."""

    @abstractmethod
    def sign_checkpoint(self, checkpoint_hash: str) -> str:
        """Sign an audit checkpoint hash with a KMS-backed key."""

    @abstractmethod
    def verify_checkpoint(self, checkpoint_hash: str, signature_hex: str) -> bool:
        """Verify an audit checkpoint signature."""
