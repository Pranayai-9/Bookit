"""Tests for AI Fallback, Token Budget Exhaustion (E13) & Comparative Evaluation (A vs B vs C)."""
from __future__ import annotations

import os
from types import SimpleNamespace

from ai.evaluation.benchmarks import run_comparative_benchmark
from ai.models.schemas import ExtractionBatch, PreferenceExtraction
from ai.providers.gemini_text import GeminiTextProvider
from ai.runtime.model_gateway import ModelGateway
from ai.runtime.outbound_policy import OutboundModelPolicy
from ai.runtime.token_budget import TokenBudgetManager
from contracts.models import FieldCategory, MemoryItem, MemoryTier, Sensitivity
from gate.gate import AuditLog
from gate.policy import DisclosurePolicy
from memory.embeddings import EmbeddingService
from memory.memory_versioning import VersionedEmbeddingStore
from memory.semantic_retrieval import SemanticMemoryRetriever
from pa.agent import PersonalAgent
from vault.crypto import EnvelopeKMS
from vault.store import TieredMemoryVault


def test_e13_token_budget_exhaustion_triggers_deterministic_fallback(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_ENABLED", "true")

    provider = GeminiTextProvider(client=SimpleNamespace(models=SimpleNamespace()))
    budget = TokenBudgetManager(max_session_tokens=10)  # Too small -> triggers fallback
    gw = ModelGateway(provider=provider, outbound_policy=OutboundModelPolicy(), token_budget=budget)

    kms = EnvelopeKMS(os.urandom(32))
    vault = TieredMemoryVault(str(tmp_path), "u1", kms)
    vault.crypto.unlock_session(ttl_s=60)
    pa = PersonalAgent("u1", vault, DisclosurePolicy("u1"), AuditLog(str(tmp_path / "a.jsonl")), model_gateway=gw)

    out = pa.understand_user_input("I don't want a packed itinerary and prefer flights not too early.")
    assert out["used_fallback"] is True
    assert gw.fallback_count >= 1
    assert any(e.attribute == "activity_density" for e in out["extractions"])


def test_comparative_evaluation_modes_a_b_c(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_ENABLED", "true")

    kms = EnvelopeKMS(os.urandom(32))
    eval_cases = [
        {"text": "I generally prefer flights that are not too early.", "expected_attribute": "departure_window"},
        {"text": "Keep the trip under 10,000 per person.", "expected_attribute": "budget"},
    ]

    # Mode A: Deterministic-only PA
    v_a = TieredMemoryVault(str(tmp_path / "a"), "u1", kms)
    v_a.crypto.unlock_session(ttl_s=60)
    pa_a = PersonalAgent("u1", v_a, DisclosurePolicy("u1"), AuditLog(str(tmp_path / "a.jsonl")))

    # Mode B: Gemini-enabled PA (mocked SDK response)
    class _SmartModels:
        def generate_content(self, model, contents, config):
            attr = "departure_window" if "flights" in contents.lower() else "budget"
            val = "no_early_flights" if attr == "departure_window" else 10000.0
            batch = ExtractionBatch(
                extractions=[
                    PreferenceExtraction(
                        user_id="u1",
                        category="dealbreakers" if attr == "departure_window" else "budget",
                        attribute=attr,
                        normalized_value=val,
                        confidence=0.95,
                        source_type="explicit_instruction",
                        evidence_reference="gemini",
                    )
                ]
            )
            return SimpleNamespace(
                text=batch.model_dump_json(),
                usage_metadata=SimpleNamespace(prompt_token_count=40, candidates_token_count=20, total_token_count=60),
            )

    gw_b = ModelGateway(GeminiTextProvider(client=SimpleNamespace(models=_SmartModels())), OutboundModelPolicy())
    v_b = TieredMemoryVault(str(tmp_path / "b"), "u1", kms)
    v_b.crypto.unlock_session(ttl_s=60)
    pa_b = PersonalAgent("u1", v_b, DisclosurePolicy("u1"), AuditLog(str(tmp_path / "b.jsonl")), model_gateway=gw_b)

    # Mode C: Gemini + Semantic Memory PA
    v_c = TieredMemoryVault(str(tmp_path / "c"), "u1", kms)
    v_c.crypto.unlock_session(ttl_s=60)
    emb_svc = EmbeddingService(provider=None)
    emb_store = VersionedEmbeddingStore(v_c.db_path, "u1")
    mem = MemoryItem(
        id="c1", owner_id="u1", tier=MemoryTier.SEMANTIC, field="interests",
        category=FieldCategory.INTERESTS, text="Loves food markets", sensitivity=Sensitivity.PUBLIC
    )
    v_c.put("u1", mem)
    emb_store.upsert("u1", emb_svc.create_encrypted_record("u1", mem.id, mem.text, v_c.crypto))
    gw_c = ModelGateway(GeminiTextProvider(client=SimpleNamespace(models=_SmartModels())), OutboundModelPolicy())
    pa_c = PersonalAgent(
        "u1", v_c, DisclosurePolicy("u1"), AuditLog(str(tmp_path / "c.jsonl")),
        model_gateway=gw_c, semantic_retriever=SemanticMemoryRetriever(v_c, emb_store, emb_svc)
    )

    metrics = run_comparative_benchmark(
        {"A_Deterministic": pa_a, "B_Gemini": pa_b, "C_Gemini_Semantic": pa_c},
        eval_cases,
    )
    assert len(metrics) == 3
    assert all(m.extraction_accuracy == 1.0 for m in metrics)
    assert all(m.privacy_policy_violations == 0 for m in metrics)
    assert metrics[2].retrieval_precision_at_k == 1.0
