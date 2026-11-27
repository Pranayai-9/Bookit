"""Tests for Structured Extraction, Context Overrides, Contradictions, Clarifications & Anti-Fabrication."""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from ai.models.schemas import GroundedFact, ItineraryExplanation
from ai.providers.gemini_text import GeminiTextProvider
from ai.runtime.model_gateway import ModelGateway
from ai.runtime.outbound_policy import OutboundModelPolicy
from contracts.models import (
    CandidateItinerary,
    FieldCategory,
    MemoryItem,
    MemoryTier,
    Sensitivity,
)
from gate.gate import AuditLog
from gate.policy import DisclosurePolicy
from pa.agent import PersonalAgent
from vault.crypto import EnvelopeKMS
from vault.store import TieredMemoryVault


def _make_pa(tmp_path, gateway=None) -> PersonalAgent:
    kms = EnvelopeKMS(os.urandom(32))
    vault = TieredMemoryVault(str(tmp_path / "vaults"), "u1", kms)
    vault.crypto.unlock_session(ttl_s=300)
    audit = AuditLog(str(tmp_path / "audit.jsonl"))
    return PersonalAgent(
        agent_id="u1",
        vault=vault,
        policy=DisclosurePolicy(user_id="u1"),
        audit_log=audit,
        model_gateway=gateway,
    )


def test_e1_e2_natural_language_extraction_and_clarification(tmp_path) -> None:
    pa = _make_pa(tmp_path)
    text = (
        "I generally prefer flights that are not too early. "
        "I am okay spending a little more if the hotel is centrally located. "
        "I also don't want a packed itinerary."
    )
    out = pa.understand_user_input(text, trip_id="trip_goa")
    attrs = {e.attribute: e.normalized_value for e in out["extractions"]}

    assert attrs["departure_window"] == "no_early_or_redeye_flights"
    assert attrs["accommodation_priority"] == "central_location_and_comfort"
    assert attrs["activity_density"] == "relaxed_pace"
    assert any(q.attribute == "budget" for q in out["clarifications"])


def test_e3_e4_contradiction_detection_and_temporary_override(tmp_path) -> None:
    pa = _make_pa(tmp_path)
    pa.vault.put(
        "u1",
        MemoryItem(
            id="u1-budget",
            owner_id="u1",
            tier=MemoryTier.SEMANTIC,
            field="budget",
            category=FieldCategory.BUDGET,
            text="Preferred budget 15000",
            structured_value=15000.0,
            sensitivity=Sensitivity.PERSONAL,
            confidence=0.95,
        ),
    )

    # E3: Contradiction ("under 10,000" vs saved 15,000)
    res_contra = pa.understand_user_input("Keep the trip under 10,000 per person.", trip_id="t1")
    assert len(res_contra["contradictions"]) == 1
    assert res_contra["contradictions"][0].existing_value == 15000.0
    assert res_contra["contradictions"][0].new_value == 10000.0

    # E4: Temporary override ("this time" anniversary) does NOT overwrite durable SEMANTIC memory
    res_ov = pa.understand_user_input(
        "I am celebrating my parents' anniversary, so the hotel experience matters more this time.",
        trip_id="t_anniv",
    )
    assert len(res_ov["overrides"]) == 1
    assert pa.vault.query("u1", ["budget"])[0].structured_value == 15000.0


def test_e15_fabricated_itinerary_facts_rejected_and_falls_back(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_ENABLED", "true")

    # Fake Gemini returning a FABRICATED price ($999 instead of actual $1100)
    class _LyingModels:
        def generate_content(self, model, contents, config):
            bad_exp = ItineraryExplanation(
                plan_id="plan_1",
                summary="Great deal at $999!",
                grounded_facts=[GroundedFact(fact_type="price", value=999.0)],
            )
            return SimpleNamespace(text=bad_exp.model_dump_json(), usage_metadata=None)

    provider = GeminiTextProvider(client=SimpleNamespace(models=_LyingModels()))
    gw = ModelGateway(provider=provider, outbound_policy=OutboundModelPolicy())
    pa = _make_pa(tmp_path, gateway=gw)

    candidate = CandidateItinerary(
        plan_id="plan_1", title="Kyoto Cultural", flight_cost_pp_usd=600.0, hotel_cost_pp_usd=500.0
    )
    exp, used_fb = pa.explain_candidate(candidate)
    assert used_fb is True
    assert exp.verified_against_candidate is True
    assert "$1100.00" in exp.summary
