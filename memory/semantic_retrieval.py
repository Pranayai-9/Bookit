"""Hybrid Semantic Memory Retrieval: Encrypted at Rest -> Temporary In-PA Decryption -> Bounded Slice."""
from __future__ import annotations

import math
import sqlite3
import time
from typing import Optional

import numpy as np
from pydantic import BaseModel, ConfigDict

from contracts.models import FieldCategory, MemoryItem, Sensitivity
from memory.embeddings import EmbeddingService
from memory.memory_versioning import VersionedEmbeddingStore
from vault.store import TieredMemoryVault, _estimate_tokens


class RetrievalFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    top_k: int = 8
    max_tokens: int = 1200
    max_memory_age_s: Optional[float] = None
    allowed_categories: Optional[list[FieldCategory]] = None
    minimum_confidence: float = 0.0
    exclude_secret: bool = False


class SemanticMemoryRetriever:
    """Authorized per-user semantic retrieval using versioned encrypted embeddings."""

    def __init__(
        self,
        vault: TieredMemoryVault,
        emb_store: VersionedEmbeddingStore,
        emb_service: EmbeddingService,
    ) -> None:
        self.vault = vault
        self.emb_store = emb_store
        self.emb_service = emb_service
        self._ephemeral_vecs: dict[str, np.ndarray] = {}

    def clear_ephemeral(self) -> None:
        """Destroy temporary decrypted search representations at end of session/turn."""
        self._ephemeral_vecs.clear()

    def retrieve(
        self,
        principal_id: str,
        query_text: str,
        fields: list[str],
        flt: Optional[RetrievalFilter] = None,
        trip_id: Optional[str] = None,
    ) -> list[MemoryItem]:
        flt = flt or RetrievalFilter()
        self.vault._assert_owner(principal_id)
        for f in fields:
            self.vault.crypto.check_access(field=f, trip_id=trip_id)

        q_vecs, _prov, target_mid, _mver, target_dims, _ = self.emb_service.embed_texts([query_text])
        q_vec = np.array(q_vecs[0], dtype=np.float32)
        q_norm = float(np.linalg.norm(q_vec))
        if q_norm > 0:
            q_vec /= q_norm

        # Load version-matched encrypted embeddings for this owner only
        emb_records = self.emb_store.list_records(
            principal_id,
            model_id=target_mid,
            embedding_version=self.emb_service.embedding_version,
        )
        emb_by_mem: dict[str, np.ndarray] = {}
        for er in emb_records:
            if er.dimensions != target_dims:
                continue
            vec = np.array(self.emb_service.decrypt_vector(er, self.vault.crypto), dtype=np.float32)
            v_norm = float(np.linalg.norm(vec))
            if v_norm > 0:
                vec /= v_norm
            emb_by_mem[er.memory_id] = vec
            self._ephemeral_vecs[er.memory_id] = vec

        now = time.time()
        placeholders = ",".join("?" for _ in fields) if fields else "?"
        field_params = fields if fields else ["__none__"]
        sql = f"""
            SELECT id, item_nonce, item_ciphertext, last_used
            FROM memories
            WHERE owner_id = ?
              AND field IN ({placeholders})
              AND (expires_at IS NULL OR expires_at > ?)
            ORDER BY last_used DESC
            LIMIT ?
        """
        with sqlite3.connect(self.vault.db_path) as conn:
            rows = conn.execute(
                sql, [self.vault.owner_id, *field_params, now, max(flt.top_k * 4, 32)]
            ).fetchall()

        scored: list[tuple[float, MemoryItem]] = []
        for item_id, i_nonce, i_ct, last_used in rows:
            item_aad = f"{self.vault.owner_id}:{item_id}:item".encode("utf-8")
            item = MemoryItem.model_validate_json(
                self.vault.crypto.decrypt_bytes(i_nonce, i_ct, item_aad).decode("utf-8")
            )
            if flt.exclude_secret and item.sensitivity == Sensitivity.SECRET:
                continue
            if item.confidence < flt.minimum_confidence:
                continue
            if flt.allowed_categories is not None and item.category not in flt.allowed_categories:
                continue
            if flt.max_memory_age_s is not None and (now - item.created_at) > flt.max_memory_age_s:
                continue

            vec = emb_by_mem.get(item_id)
            sim = float(np.dot(q_vec, vec)) if vec is not None else 0.0
            age_days = max(0.0, (now - last_used) / 86400.0)
            recency = math.exp(-0.02 * age_days)
            score = 0.55 * sim + 0.20 * recency + 0.15 * item.importance + 0.10 * item.confidence
            scored.append((score, item))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        out: list[MemoryItem] = []
        tokens_used = 0
        for _s, item in scored[: flt.top_k]:
            toks = _estimate_tokens(item.text)
            if tokens_used + toks > flt.max_tokens and out:
                break
            tokens_used += toks
            out.append(item)

        self.clear_ephemeral()
        return out
