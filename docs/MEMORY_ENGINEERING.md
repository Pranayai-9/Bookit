# Semantic Memory Engineering & Encrypted Vector Retrieval

## 1. Encryption & Vector Search Design
Persisted embeddings are stored encrypted at rest in each user's isolated SQLite vault (`embedding_records` table in `memory/memory_versioning.py`) using AES-256-GCM with per-record AAD (`owner_id:memory_id:model_id:embedding_version`).

**Retrieval Lifecycle (`memory/semantic_retrieval.py`)**:
1. Authorize `principal_id == owner_id` and `VaultCrypto.check_access()`.
2. Query only version-matched `EmbeddingRecord`s for the active `model_id` and `embedding_version`.
3. Temporarily decrypt vectors in-process inside the Personal Agent.
4. Compute cosine similarity + recency + importance + confidence rerank with metadata filters (`top_k`, `max_tokens`, `max_memory_age_s`, `allowed_categories`, `minimum_confidence`, `exclude_secret`).
5. Call `clear_ephemeral()` to discard temporary in-memory vectors immediately.

## 2. Versioned Migrations
`migrate_vault_embeddings()` re-embeds all authorized records for an owner when upgrading embedding models or dimensions without losing decryptability or mixing incompatible vector spaces.

## 3. Retention & Cascading Deletion
`RetentionManager` (`memory/retention.py`) enforces configurable TTLs per memory tier/source and cascades deletions across SQLite `memories`, `embedding_records`, RAM `_working`, and `_vec_cache`, recording a `DeletionTombstone` with zero sensitive content retained.
