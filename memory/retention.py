"""Configurable Memory Retention & Cascading Deletion / Revocation."""
from __future__ import annotations

import sqlite3
import time
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from contracts.models import MemoryTier, Sensitivity
from memory.memory_versioning import VersionedEmbeddingStore
from vault.store import TieredMemoryVault


class RetentionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_ttl_s: int = 3600
    trip_ttl_s: int = 86400 * 14
    inferred_ttl_s: int = 86400 * 7
    confirmed_ttl_s: Optional[int] = None
    sensitive_requires_auth: bool = True


class DeletionTombstone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_id: str
    memory_id: str
    deleted_at: float = Field(default_factory=time.time)
    reason: str
    records_removed: int


class RetentionManager:
    """Propagates expiration and deletion across DB records, embeddings, RAM caches, and working tier."""

    def __init__(self, policy: Optional[RetentionPolicy] = None) -> None:
        self.policy = policy or RetentionPolicy()
        self.tombstones: list[DeletionTombstone] = []

    def ttl_for(self, tier: MemoryTier, source: str, sensitivity: Sensitivity) -> Optional[int]:
        if tier == MemoryTier.WORKING:
            return self.policy.session_ttl_s
        if source == "trip_temporary":
            return self.policy.trip_ttl_s
        if source in {"inferred", "group_inferred"}:
            return self.policy.inferred_ttl_s
        if sensitivity == Sensitivity.SECRET and self.policy.sensitive_requires_auth:
            return self.policy.trip_ttl_s
        return self.policy.confirmed_ttl_s

    def delete_memory(
        self,
        vault: TieredMemoryVault,
        principal_id: str,
        memory_id: str,
        emb_store: Optional[VersionedEmbeddingStore] = None,
        reason: str = "user_revoked",
    ) -> DeletionTombstone:
        """Delete a memory across DB, encrypted embeddings, RAM working tier, and vector cache."""
        vault._assert_owner(principal_id)
        removed = 0
        if memory_id in vault._working:
            del vault._working[memory_id]
            removed += 1
        vault._vec_cache.pop(memory_id, None)

        with sqlite3.connect(vault.db_path) as conn:
            cur = conn.execute(
                "DELETE FROM memories WHERE owner_id = ? AND id = ?",
                (vault.owner_id, memory_id),
            )
            removed += cur.rowcount
            conn.commit()

        if emb_store is not None:
            removed += emb_store.delete_for_memory(principal_id, memory_id)

        tombstone = DeletionTombstone(
            owner_id=vault.owner_id,
            memory_id=memory_id,
            reason=reason,
            records_removed=removed,
        )
        self.tombstones.append(tombstone)
        return tombstone
