"""Version-Aware Embedding Persistence & Migration (never mixes incompatible dimensions/models)."""
from __future__ import annotations

import sqlite3
import time

from pydantic import BaseModel, ConfigDict

from memory.embeddings import EmbeddingRecord, EmbeddingService
from vault.store import TieredMemoryVault


class MigrationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner_id: str
    migrated_count: int
    target_provider: str
    target_model_id: str
    target_dimensions: int
    target_embedding_version: str


class VersionedEmbeddingStore:
    """Per-user encrypted versioned embedding store in the user's own SQLite vault DB."""

    def __init__(self, db_path: str, owner_id: str) -> None:
        self.db_path = db_path
        self.owner_id = owner_id
        self._init_table()

    def _init_table(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS embedding_records (
                    embedding_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    memory_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    dimensions INTEGER NOT NULL,
                    embedding_version TEXT NOT NULL,
                    nonce BLOB NOT NULL,
                    encrypted_vector BLOB NOT NULL,
                    created_at REAL NOT NULL,
                    UNIQUE(owner_id, memory_id, model_id, embedding_version)
                )
                """
            )
            conn.commit()

    def upsert(self, principal_id: str, rec: EmbeddingRecord) -> None:
        if principal_id != self.owner_id or rec.owner_id != self.owner_id:
            raise PermissionError("ABAC DENY: Cross-tenant embedding write blocked.")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO embedding_records (
                    embedding_id, owner_id, memory_id, provider, model_id, model_version,
                    dimensions, embedding_version, nonce, encrypted_vector, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.embedding_id,
                    rec.owner_id,
                    rec.memory_id,
                    rec.provider,
                    rec.model_id,
                    rec.model_version,
                    rec.dimensions,
                    rec.embedding_version,
                    rec.nonce,
                    rec.encrypted_vector,
                    rec.created_at,
                ),
            )
            conn.commit()

    def list_records(
        self,
        principal_id: str,
        model_id: str | None = None,
        embedding_version: str | None = None,
    ) -> list[EmbeddingRecord]:
        if principal_id != self.owner_id:
            raise PermissionError("ABAC DENY: Cross-tenant embedding read blocked.")
        sql = (
            "SELECT embedding_id, owner_id, memory_id, provider, model_id, model_version, "
            "dimensions, embedding_version, nonce, encrypted_vector, created_at "
            "FROM embedding_records WHERE owner_id = ?"
        )
        params: list[object] = [self.owner_id]
        if model_id is not None:
            sql += " AND model_id = ?"
            params.append(model_id)
        if embedding_version is not None:
            sql += " AND embedding_version = ?"
            params.append(embedding_version)
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            EmbeddingRecord(
                embedding_id=r[0],
                owner_id=r[1],
                memory_id=r[2],
                provider=r[3],
                model_id=r[4],
                model_version=r[5],
                dimensions=r[6],
                embedding_version=r[7],
                nonce=r[8],
                encrypted_vector=r[9],
                created_at=r[10],
            )
            for r in rows
        ]

    def delete_for_memory(self, principal_id: str, memory_id: str) -> int:
        if principal_id != self.owner_id:
            raise PermissionError("ABAC DENY: Cross-tenant embedding delete blocked.")
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "DELETE FROM embedding_records WHERE owner_id = ? AND memory_id = ?",
                (self.owner_id, memory_id),
            )
            conn.commit()
            return cur.rowcount


def migrate_vault_embeddings(
    vault: TieredMemoryVault,
    principal_id: str,
    target_service: EmbeddingService,
    emb_store: VersionedEmbeddingStore,
) -> MigrationReport:
    """Re-embed all authorized memories into target model/version without losing decryptability."""
    vault._assert_owner(principal_id)
    vault.crypto.check_access()

    with sqlite3.connect(vault.db_path) as conn:
        rows = conn.execute(
            "SELECT id, item_nonce, item_ciphertext FROM memories WHERE owner_id = ?",
            (vault.owner_id,),
        ).fetchall()

    migrated = 0
    last_prov, last_mid, last_dims = "local_fallback", "hash-ngram-64", target_service.fallback_dim
    for item_id, i_nonce, i_ct in rows:
        item_aad = f"{vault.owner_id}:{item_id}:item".encode("utf-8")
        plaintext = vault.crypto.decrypt_bytes(i_nonce, i_ct, item_aad).decode("utf-8")
        rec = target_service.create_encrypted_record(
            owner_id=vault.owner_id,
            memory_id=item_id,
            text=plaintext,
            crypto=vault.crypto,
        )
        emb_store.upsert(principal_id, rec)
        last_prov, last_mid, last_dims = rec.provider, rec.model_id, rec.dimensions
        migrated += 1

    return MigrationReport(
        owner_id=vault.owner_id,
        migrated_count=migrated,
        target_provider=last_prov,
        target_model_id=last_mid,
        target_dimensions=last_dims,
        target_embedding_version=target_service.embedding_version,
    )
