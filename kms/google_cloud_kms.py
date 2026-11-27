"""Google Cloud KMS Adapter for Production Envelope Encryption."""
from __future__ import annotations

import hashlib
import hmac
import os
from typing import Any, Optional

from kms.base import BaseKMS, KMSUnavailableError, WrappedDEK


class GoogleCloudKMS(BaseKMS):
    """Production Cloud KMS adapter configured via environment variables."""

    def __init__(self, client: Optional[Any] = None) -> None:
        self._client = client
        self.project = os.environ.get("GCP_KMS_PROJECT", "")
        self.location = os.environ.get("GCP_KMS_LOCATION", "global")
        self.key_ring = os.environ.get("GCP_KMS_KEY_RING", "")
        self.key_name = os.environ.get("GCP_KMS_KEY_NAME", "")

    @property
    def resource_name(self) -> str:
        return (
            f"projects/{self.project}/locations/{self.location}/"
            f"keyRings/{self.key_ring}/cryptoKeys/{self.key_name}"
        )

    def _require_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not (self.project and self.key_ring and self.key_name):
            raise KMSUnavailableError("Google Cloud KMS environment variables are not configured.")
        try:
            from google.cloud import kms  # type: ignore[import-untyped]
        except ImportError as exc:
            raise KMSUnavailableError("google-cloud-kms package is not installed.") from exc
        self._client = kms.KeyManagementServiceClient()
        return self._client

    def current_kek_version(self) -> int:
        return int(os.environ.get("GCP_KMS_KEK_VERSION", "1"))

    def wrap_dek(self, user_id: str, dek: bytes) -> WrappedDEK:
        client = self._require_client()
        aad = f"dek-wrap:{user_id}".encode("utf-8")
        resp = client.encrypt(
            request={"name": self.resource_name, "plaintext": dek, "additional_authenticated_data": aad}
        )
        return WrappedDEK(
            user_id=user_id,
            key_id=self.resource_name,
            kek_version=self.current_kek_version(),
            nonce=b"",
            ciphertext=bytes(resp.ciphertext),
            status="ACTIVE",
        )

    def unwrap_dek(self, wrapped: WrappedDEK) -> bytes:
        client = self._require_client()
        aad = f"dek-wrap:{wrapped.user_id}".encode("utf-8")
        resp = client.decrypt(
            request={
                "name": self.resource_name,
                "ciphertext": wrapped.ciphertext,
                "additional_authenticated_data": aad,
            }
        )
        return bytes(resp.plaintext)

    def rotate_kek(self) -> int:
        raise KMSUnavailableError("Cloud KMS key rotation is managed via GCP IAM/Terraform schedule.")

    def revoke_kek_version(self, version: int) -> None:
        raise KMSUnavailableError("Cloud KMS key version destruction is managed via GCP KMS API.")

    def sign_checkpoint(self, checkpoint_hash: str) -> str:
        key = os.environ.get("BOOKIT_AUDIT_CHECKPOINT_KEY", "").encode("utf-8")
        if not key:
            raise KMSUnavailableError("Audit checkpoint signing key not configured.")
        return hmac.new(key, checkpoint_hash.encode("utf-8"), hashlib.sha256).hexdigest()

    def verify_checkpoint(self, checkpoint_hash: str, signature_hex: str) -> bool:
        key = os.environ.get("BOOKIT_AUDIT_CHECKPOINT_KEY", "").encode("utf-8")
        if not key:
            return False
        expected = hmac.new(key, checkpoint_hash.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_hex)
