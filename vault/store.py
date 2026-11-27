"""Tiered Encrypted Memory Vault with Bounded O(k) Hybrid Retrieval & ABAC."""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import time
from typing import Optional

import numpy as np

from contracts.models import FieldCategory, MemoryItem, MemoryTier, Sensitivity
from vault.crypto import EnvelopeKMS, VaultCrypto, VaultLockedError


def compute_text_embedding(text: str, dim: int = 64) -> list[float]:
    """Deterministic lightweight n-gram embedding for offline/dev hybrid retrieval."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = text.lower().split()
    for tok in tokens:
        h = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(h[:2], "little") % dim
        sign = 1.0 if (h[2] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


class TieredMemoryVault:
    """Per-user encrypted tiered memory (working, episodic, semantic, profile)."""

    def __init__(self, vault_dir: str, owner_id: str, kms: EnvelopeKMS) -> None:
        self.owner_id = owner_id
        self.vault_dir = vault_dir
        os.makedirs(vault_dir, exist_ok=True)
        self.db_path = os.path.join(vault_dir, f"{owner_id}_vault.db")
        self.dek_path = os.path.join(vault_dir, f"{owner_id}_dek.wrapped")
        self.crypto = VaultCrypto(owner_id=owner_id, dek_path=self.dek_path, kms=kms)
        self._working: dict[str, MemoryItem] = {}
        self._vec_cache: dict[str, np.ndarray] = {}
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    field TEXT NOT NULL,
                    category TEXT NOT NULL,
                    sensitivity TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    last_used REAL NOT NULL,
                    expires_at REAL,
                    item_nonce BLOB NOT NULL,
                    item_ciphertext BLOB NOT NULL,
                    emb_nonce BLOB NOT NULL,
                    emb_ciphertext BLOB NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_mem_owner_field ON memories(owner_id, field)"
            )
            conn.commit()

    def lock(self) -> None:
        """Lock vault, drop in-RAM working tier and decrypted vector cache."""
        self._working.clear()
        self._vec_cache.clear()
        self.crypto.lock()

    def crypto_shred(self) -> None:
        """Irreversibly shred DEK and drop all in-RAM caches."""
        self._working.clear()
        self._vec_cache.clear()
        self.crypto.crypto_shred()

    def _assert_owner(self, principal_id: str) -> None:
        if principal_id != self.owner_id:
            raise PermissionError(
                f"ABAC DENY: principal '{principal_id}' cannot access '{self.owner_id}' vault."
            )

    def put(self, principal_id: str, item: MemoryItem, owner_approved: bool = False) -> None:
        self._assert_owner(principal_id)
        if item.owner_id != self.owner_id:
            raise PermissionError("ABAC DENY: item.owner_id mismatch.")

        # R5 Memory Poisoning Defense: group-derived inferences cannot enter durable
        # semantic/profile memory without explicit owner approval.
        if (
            item.source == "group_inferred"
            and item.tier in (MemoryTier.SEMANTIC, MemoryTier.PROFILE)
            and not owner_approved
        ):
            raise PermissionError(
                "POISONING GUARD: Group-inferred preferences are quarantined until owner_approved=True."
            )

        if item.tier == MemoryTier.WORKING:
            self.crypto.check_access(field=item.field)
            self._working[item.id] = item
            return

        emb = item.embedding or compute_text_embedding(f"{item.field} {' '.join(item.tags)} {item.text}")
        item_to_store = item.model_copy(update={"embedding": None})
        item_aad = f"{self.owner_id}:{item.id}:item".encode("utf-8")
        emb_aad = f"{self.owner_id}:{item.id}:emb".encode("utf-8")

        item_nonce, item_ct = self.crypto.encrypt_bytes(
            item_to_store.model_dump_json().encode("utf-8"), item_aad
        )
        emb_bytes = json.dumps(emb).encode("utf-8")
        emb_nonce, emb_ct = self.crypto.encrypt_bytes(emb_bytes, emb_aad)

        expires_at = (item.created_at + item.ttl_s) if item.ttl_s is not None else None
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO memories (
                    id, owner_id, tier, field, category, sensitivity,
                    created_at, last_used, expires_at,
                    item_nonce, item_ciphertext, emb_nonce, emb_ciphertext
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    self.owner_id,
                    item.tier.value,
                    item.field,
                    item.category.value,
                    item.sensitivity.value,
                    item.created_at,
                    item.last_used,
                    expires_at,
                    item_nonce,
                    item_ct,
                    emb_nonce,
                    emb_ct,
                ),
            )
            conn.commit()
        self._vec_cache[item.id] = np.array(emb, dtype=np.float32)

    def query(
        self,
        principal_id: str,
        fields: list[str],
        query_text: str = "",
        trip_id: Optional[str] = None,
        top_k: int = 12,
        max_tokens: int = 1500,
    ) -> list[MemoryItem]:
        """Hybrid bounded retrieval:
        1. ABAC + Lock/Scope check
        2. SQL field filter (O(k) bounded scan)
        3. Vector cosine similarity + recency/importance/confidence rerank
        4. Hard token budget cap
        """
        self._assert_owner(principal_id)
        for f in fields:
            self.crypto.check_access(field=f, trip_id=trip_id)

        if not fields:
            return []

        now = time.time()
        q_vec = np.array(compute_text_embedding(query_text or " ".join(fields)), dtype=np.float32)
        candidates: list[tuple[float, MemoryItem]] = []

        # Include working-tier items in scope
        for w_item in self._working.values():
            if w_item.field in fields:
                w_vec = np.array(
                    w_item.embedding or compute_text_embedding(w_item.text), dtype=np.float32
                )
                sim = float(np.dot(q_vec, w_vec))
                score = 0.5 * sim + 0.2 * 1.0 + 0.2 * w_item.importance + 0.1 * w_item.confidence
                candidates.append((score, w_item))

        # Bound DB candidate scan by field index + top_k*3 prefilter
        placeholders = ",".join("?" for _ in fields)
        sql = f"""
            SELECT id, item_nonce, item_ciphertext, emb_nonce, emb_ciphertext,
                   created_at, last_used
            FROM memories
            WHERE owner_id = ?
              AND field IN ({placeholders})
              AND (expires_at IS NULL OR expires_at > ?)
            ORDER BY last_used DESC
            LIMIT ?
        """
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                sql, [self.owner_id, *fields, now, max(top_k * 3, 24)]
            ).fetchall()

        for item_id, i_nonce, i_ct, e_nonce, e_ct, _created, last_used in rows:
            if item_id not in self._vec_cache:
                emb_aad = f"{self.owner_id}:{item_id}:emb".encode("utf-8")
                emb_list = json.loads(self.crypto.decrypt_bytes(e_nonce, e_ct, emb_aad).decode("utf-8"))
                self._vec_cache[item_id] = np.array(emb_list, dtype=np.float32)

            vec = self._vec_cache[item_id]
            sim = float(np.dot(q_vec, vec))
            age_days = max(0.0, (now - last_used) / 86400.0)
            recency_decay = math.exp(-0.02 * age_days)

            item_aad = f"{self.owner_id}:{item_id}:item".encode("utf-8")
            item = MemoryItem.model_validate_json(
                self.crypto.decrypt_bytes(i_nonce, i_ct, item_aad).decode("utf-8")
            )
            score = (
                0.5 * sim
                + 0.2 * recency_decay
                + 0.2 * item.importance
                + 0.1 * item.confidence
            )
            candidates.append((score, item))

        candidates.sort(key=lambda pair: pair[0], reverse=True)
        selected: list[MemoryItem] = []
        token_budget_used = 0
        for _score, item in candidates[:top_k]:
            toks = _estimate_tokens(item.text)
            if token_budget_used + toks > max_tokens and selected:
                break
            token_budget_used += toks
            selected.append(item)
        return selected

    def consolidate(self, principal_id: str) -> int:
        """Offline per-user consolidation: purge expired items, rebuild compact PROFILE card."""
        self._assert_owner(principal_id)
        self.crypto.check_access()
        now = time.time()
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "DELETE FROM memories WHERE owner_id = ? AND expires_at IS NOT NULL AND expires_at <= ?",
                (self.owner_id, now),
            )
            purged = cur.rowcount
            rows = conn.execute(
                """
                SELECT id, item_nonce, item_ciphertext
                FROM memories
                WHERE owner_id = ? AND tier = ?
                ORDER BY last_used DESC
                LIMIT 20
                """,
                (self.owner_id, MemoryTier.SEMANTIC.value),
            ).fetchall()
            conn.commit()

        facts: list[str] = []
        tok_used = 0
        for item_id, i_nonce, i_ct in rows:
            item_aad = f"{self.owner_id}:{item_id}:item".encode("utf-8")
            item = MemoryItem.model_validate_json(
                self.crypto.decrypt_bytes(i_nonce, i_ct, item_aad).decode("utf-8")
            )
            snippet = f"{item.field}: {item.text}"
            t = _estimate_tokens(snippet)
            if tok_used + t > 1500:
                break
            facts.append(snippet)
            tok_used += t

        profile_card = MemoryItem(
            id=f"profile-{self.owner_id}",
            owner_id=self.owner_id,
            tier=MemoryTier.PROFILE,
            field="profile_card",
            category=FieldCategory.GENERAL,
            text=" | ".join(facts) if facts else "No semantic facts yet.",
            sensitivity=Sensitivity.PERSONAL,
            confidence=1.0,
            importance=1.0,
            source="consolidation",
        )
        self.put(principal_id, profile_card)
        return purged
