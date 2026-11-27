"""Tests for Versioned Encrypted Semantic Memory, Hybrid Retrieval & Cascading Retention."""
from __future__ import annotations

import os

import pytest

from contracts.models import FieldCategory, MemoryItem, MemoryTier, Sensitivity
from memory.embeddings import EmbeddingService
from memory.memory_versioning import VersionedEmbeddingStore
from memory.retention import RetentionManager, RetentionPolicy
from memory.semantic_retrieval import RetrievalFilter, SemanticMemoryRetriever
from vault.crypto import EnvelopeKMS
from vault.store import TieredMemoryVault


def test_semantic_retrieval_encrypted_at_rest_and_tenant_isolated(tmp_path) -> None:
    kms = EnvelopeKMS(os.urandom(32))
    v1 = TieredMemoryVault(str(tmp_path), "u1", kms)
    v1.crypto.unlock_session(ttl_s=120)

    emb_service = EmbeddingService(provider=None, embedding_version="v1")
    emb_store = VersionedEmbeddingStore(v1.db_path, "u1")

    items = [
        MemoryItem(
            id="m-food",
            owner_id="u1",
            tier=MemoryTier.SEMANTIC,
            field="interests",
            category=FieldCategory.INTERESTS,
            text="Loves vegan street food markets and night bazaars.",
            sensitivity=Sensitivity.PUBLIC,
            confidence=0.95,
        ),
        MemoryItem(
            id="m-sec",
            owner_id="u1",
            tier=MemoryTier.SEMANTIC,
            field="health",
            category=FieldCategory.HEALTH,
            text="Secret medical record CANARY-SECRET-1",
            sensitivity=Sensitivity.SECRET,
            confidence=0.99,
        ),
    ]
    for it in items:
        v1.put("u1", it)
        rec = emb_service.create_encrypted_record("u1", it.id, it.text, v1.crypto)
        emb_store.upsert("u1", rec)

    retriever = SemanticMemoryRetriever(v1, emb_store, emb_service)
    res = retriever.retrieve(
        principal_id="u1",
        query_text="street food",
        fields=["interests", "health"],
        flt=RetrievalFilter(top_k=5, exclude_secret=True),
    )
    assert len(res) == 1
    assert res[0].id == "m-food"
    assert retriever._ephemeral_vecs == {}  # Temporary search vectors cleared!

    # Cross-tenant retrieval blocked
    with pytest.raises(PermissionError, match="ABAC DENY"):
        retriever.retrieve(principal_id="u2", query_text="food", fields=["interests"])


def test_retention_deletion_cascades_across_db_embeddings_and_caches(tmp_path) -> None:
    kms = EnvelopeKMS(os.urandom(32))
    vault = TieredMemoryVault(str(tmp_path), "u1", kms)
    vault.crypto.unlock_session(ttl_s=120)

    emb_service = EmbeddingService(provider=None)
    emb_store = VersionedEmbeddingStore(vault.db_path, "u1")

    item = MemoryItem(
        id="m-del",
        owner_id="u1",
        tier=MemoryTier.SEMANTIC,
        field="diet",
        category=FieldCategory.DIET,
        text="Sensitive dietary note",
        sensitivity=Sensitivity.SENSITIVE,
    )
    vault.put("u1", item)
    emb_store.upsert("u1", emb_service.create_encrypted_record("u1", item.id, item.text, vault.crypto))

    rm = RetentionManager(RetentionPolicy(inferred_ttl_s=3600))
    tombstone = rm.delete_memory(vault, "u1", "m-del", emb_store=emb_store, reason="user_erasure")
    assert tombstone.records_removed >= 2
    assert vault.query("u1", ["diet"]) == []
    assert emb_store.list_records("u1") == []
