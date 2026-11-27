"""Versioned Embedding Records & Provider-Backed Embedding Service with Fallback."""
from __future__ import annotations

import json
import time
import uuid
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from ai.providers.base import BaseEmbeddingProvider, EmbeddingRequest, ProviderError
from vault.crypto import VaultCrypto
from vault.store import compute_text_embedding


class EmbeddingRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    embedding_id: str
    owner_id: str
    memory_id: str
    provider: str
    model_id: str
    model_version: str
    dimensions: int
    embedding_version: str
    nonce: bytes
    encrypted_vector: bytes
    created_at: float = Field(default_factory=time.time)


class EmbeddingService:
    """Generates embeddings via BaseEmbeddingProvider with deterministic fallback."""

    def __init__(
        self,
        provider: Optional[BaseEmbeddingProvider] = None,
        embedding_version: str = "v1",
        fallback_dim: int = 64,
    ) -> None:
        self.provider = provider
        self.embedding_version = embedding_version
        self.fallback_dim = fallback_dim

    def embed_texts(self, texts: list[str]) -> tuple[list[list[float]], str, str, str, int, bool]:
        """Return (vectors, provider_name, model_id, model_version, dimensions, used_fallback)."""
        if self.provider is not None and self.provider.is_available():
            try:
                resp = self.provider.embed(EmbeddingRequest(texts=texts))
                return (
                    resp.vectors,
                    resp.provider_name,
                    resp.model_id,
                    resp.model_version,
                    resp.dimensions,
                    False,
                )
            except ProviderError:
                pass

        vectors = [compute_text_embedding(t, dim=self.fallback_dim) for t in texts]
        return (
            vectors,
            "local_fallback",
            "hash-ngram-64",
            "v1",
            self.fallback_dim,
            True,
        )

    def create_encrypted_record(
        self,
        owner_id: str,
        memory_id: str,
        text: str,
        crypto: VaultCrypto,
    ) -> EmbeddingRecord:
        vecs, prov, mid, mver, dims, _ = self.embed_texts([text])
        emb_id = f"emb_{uuid.uuid4().hex[:12]}"
        aad = f"{owner_id}:{memory_id}:{mid}:{self.embedding_version}".encode("utf-8")
        nonce, ct = crypto.encrypt_bytes(json.dumps(vecs[0]).encode("utf-8"), aad)
        return EmbeddingRecord(
            embedding_id=emb_id,
            owner_id=owner_id,
            memory_id=memory_id,
            provider=prov,
            model_id=mid,
            model_version=mver,
            dimensions=dims,
            embedding_version=self.embedding_version,
            nonce=nonce,
            encrypted_vector=ct,
        )

    @staticmethod
    def decrypt_vector(record: EmbeddingRecord, crypto: VaultCrypto) -> list[float]:
        aad = f"{record.owner_id}:{record.memory_id}:{record.model_id}:{record.embedding_version}".encode("utf-8")
        raw = crypto.decrypt_bytes(record.nonce, record.encrypted_vector, aad)
        return [float(x) for x in json.loads(raw.decode("utf-8"))]
