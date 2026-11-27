"""Tests for Versioned Embedding Migration (E14) preserving decryptability and model isolation."""
from __future__ import annotations

import os
from types import SimpleNamespace

from ai.providers.gemini_embeddings import GeminiEmbeddingProvider
from contracts.models import FieldCategory, MemoryItem, MemoryTier, Sensitivity
from memory.embeddings import EmbeddingService
from memory.memory_versioning import VersionedEmbeddingStore, migrate_vault_embeddings
from memory.semantic_retrieval import SemanticMemoryRetriever
from vault.crypto import EnvelopeKMS
from vault.store import TieredMemoryVault


def test_e14_embedding_model_migration_preserves_decryptability(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_ENABLED", "true")

    kms = EnvelopeKMS(os.urandom(32))
    vault = TieredMemoryVault(str(tmp_path), "u1", kms)
    vault.crypto.unlock_session(ttl_s=120)

    # Seed under v1 (64-dim local)
    v1_service = EmbeddingService(provider=None, embedding_version="v1", fallback_dim=64)
    emb_store = VersionedEmbeddingStore(vault.db_path, "u1")

    item = MemoryItem(
        id="m-mig",
        owner_id="u1",
        tier=MemoryTier.SEMANTIC,
        field="interests",
        category=FieldCategory.INTERESTS,
        text="Prefers boutique quiet hotels near temples.",
        sensitivity=Sensitivity.PUBLIC,
    )
    vault.put("u1", item)
    emb_store.upsert("u1", v1_service.create_encrypted_record("u1", item.id, item.text, vault.crypto))

    # Migrate to v2 (8-dim Gemini embedding-2 mock)
    class _FakeEmbedModels:
        def embed_content(self, model, contents):
            return SimpleNamespace(
                model_version="v2",
                embeddings=[SimpleNamespace(values=[0.25] * 8) for _ in contents],
            )

    gem_ep = GeminiEmbeddingProvider(client=SimpleNamespace(models=_FakeEmbedModels()))
    v2_service = EmbeddingService(provider=gem_ep, embedding_version="v2")

    report = migrate_vault_embeddings(vault, "u1", v2_service, emb_store)
    assert report.migrated_count == 1
    assert report.target_dimensions == 8
    assert report.target_embedding_version == "v2"

    # Retrieval under v2 uses only v2 8-dim records and never mixes v1 64-dim records
    retriever = SemanticMemoryRetriever(vault, emb_store, v2_service)
    res = retriever.retrieve("u1", "quiet hotel", ["interests"])
    assert len(res) == 1 and res[0].id == "m-mig"
