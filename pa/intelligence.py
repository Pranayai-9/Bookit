"""Personal Agent Intelligence Operations: Extraction, Context, Contradictions, Explanations & Clarifications."""
from __future__ import annotations

import re
import time
from typing import Any, Optional

from ai.models.schemas import (
    ClarificationQuestion,
    ContextualOverride,
    ContradictionReport,
    ExtractionBatch,
    GroundedFact,
    ItineraryExplanation,
    PreferenceExtraction,
)
from ai.prompts.templates import (
    ITINERARY_EXPLANATION_SYSTEM,
    PREFERENCE_EXTRACTION_SYSTEM,
)
from ai.runtime.model_gateway import ModelGateway
from ai.runtime.outbound_policy import OutboundModelDecision
from ai.runtime.response_validator import ResponseValidationError, verify_explanation_grounding
from contracts.models import CandidateItinerary, MemoryItem, Sensitivity


def _deterministic_extract(user_id: str, text: str) -> ExtractionBatch:
    """Deterministic NLP fallback when Gemini is disabled, unavailable, or fails."""
    lower = text.lower()
    extractions: list[PreferenceExtraction] = []
    clarifications: list[ClarificationQuestion] = []
    now = time.time()

    if "not too early" in lower or "no red-eye" in lower or "late morning" in lower:
        extractions.append(
            PreferenceExtraction(
                user_id=user_id,
                category="dealbreakers",
                attribute="departure_window",
                normalized_value="no_early_or_redeye_flights",
                confidence=0.88,
                source_type="explicit_instruction",
                evidence_reference="user_utterance",
                sensitivity_level=Sensitivity.PERSONAL,
                requires_confirmation=False,
            )
        )

    if "centrally located" in lower or "central" in lower or "hotel experience" in lower:
        is_temp = any(k in lower for k in ("this time", "anniversary", "this trip"))
        extractions.append(
            PreferenceExtraction(
                user_id=user_id,
                category="interests",
                attribute="accommodation_priority",
                normalized_value="central_location_and_comfort",
                confidence=0.85,
                source_type="temporary_trip_preference" if is_temp else "inferred_preference",
                evidence_reference="user_utterance",
                sensitivity_level=Sensitivity.PERSONAL,
                expires_at=(now + 86400 * 14) if is_temp else None,
                requires_confirmation=False,
            )
        )

    if "don't want a packed" in lower or "not packed" in lower or "relaxed pace" in lower:
        extractions.append(
            PreferenceExtraction(
                user_id=user_id,
                category="mobility",
                attribute="activity_density",
                normalized_value="relaxed_pace",
                confidence=0.90,
                source_type="explicit_instruction",
                evidence_reference="user_utterance",
                sensitivity_level=Sensitivity.PERSONAL,
                requires_confirmation=False,
            )
        )

    # Budget number detection (e.g. "under 10000" or "$1400" or "₹10,000")
    m_budget = re.search(r"(?:under|below|max|budget)\s*(?:₹|\$|usd|inr)?\s*([\d,]+)", lower)
    if m_budget:
        amount = float(m_budget.group(1).replace(",", ""))
        extractions.append(
            PreferenceExtraction(
                user_id=user_id,
                category="budget",
                attribute="budget",
                normalized_value=amount,
                confidence=0.92,
                source_type="explicit_instruction",
                evidence_reference="user_utterance",
                sensitivity_level=Sensitivity.PERSONAL,
                requires_confirmation=False,
            )
        )
    elif "spending a little more" in lower or "flexible" in lower:
        clarifications.append(
            ClarificationQuestion(
                attribute="budget",
                reason="uncertain_high_impact",
                priority=2,
                question="By 'spending a little more', what maximum per-person budget should I use for this trip?",
            )
        )

    if any(k in lower for k in ("diabetes", "knee", "surgery", "allergy", "medical")):
        extractions.append(
            PreferenceExtraction(
                user_id=user_id,
                category="health",
                attribute="health_constraint",
                normalized_value="requires_special_accommodation",
                confidence=0.80,
                source_type="inferred_preference",
                evidence_reference="user_utterance",
                sensitivity_level=Sensitivity.SENSITIVE,
                requires_confirmation=True,
            )
        )

    return ExtractionBatch(extractions=extractions, clarifications=clarifications)


def extract_preferences(
    gateway: Optional[ModelGateway],
    user_id: str,
    user_text: str,
    memories: list[MemoryItem],
) -> tuple[ExtractionBatch, bool]:
    """Run preference extraction through ModelGateway with deterministic fallback."""
    if gateway is None:
        return _deterministic_extract(user_id, user_text), True

    def _fb(_dec: OutboundModelDecision) -> ExtractionBatch:
        return _deterministic_extract(user_id, user_text)

    batch, used_fb, _resp = gateway.run_structured(
        user_id=user_id,
        purpose="preference_extraction",
        allowed_fields=["budget", "diet", "mobility", "interests", "dealbreakers"],
        memories=memories,
        user_text=user_text,
        system_prompt=PREFERENCE_EXTRACTION_SYSTEM,
        schema_cls=ExtractionBatch,
        deterministic_fallback=_fb,
    )
    # Enforce user_id binding & high-impact sensitivity confirmation rule
    fixed: list[PreferenceExtraction] = []
    for ext in batch.extractions:
        req_conf = ext.requires_confirmation or (
            ext.sensitivity_level in (Sensitivity.SENSITIVE, Sensitivity.SECRET)
            and ext.source_type == "inferred_preference"
        )
        fixed.append(ext.model_copy(update={"user_id": user_id, "requires_confirmation": req_conf}))
    return batch.model_copy(update={"extractions": fixed}), used_fb


def detect_contradictions_and_overrides(
    user_id: str,
    trip_id: str,
    extractions: list[PreferenceExtraction],
    existing_memories: list[MemoryItem],
    user_text: str,
) -> tuple[list[ContradictionReport], list[ContextualOverride]]:
    """Compare extracted preferences against durable memories to detect contradictions & trip overrides."""
    contradictions: list[ContradictionReport] = []
    overrides: list[ContextualOverride] = []
    lower = user_text.lower()
    is_temp_cue = any(k in lower for k in ("this time", "this trip", "anniversary", "for now"))

    mem_by_field: dict[str, MemoryItem] = {m.field: m for m in existing_memories}

    for ext in extractions:
        existing = mem_by_field.get(ext.attribute) or mem_by_field.get(ext.category)
        if existing is None:
            if ext.source_type == "temporary_trip_preference":
                overrides.append(
                    ContextualOverride(
                        user_id=user_id,
                        trip_id=trip_id,
                        attribute=ext.attribute,
                        long_term_value=None,
                        temporary_trip_value=ext.normalized_value,
                        reason_summary="Temporary trip preference",
                    )
                )
            continue

        old_val = existing.structured_value if existing.structured_value is not None else existing.text
        if old_val != ext.normalized_value:
            if is_temp_cue or ext.source_type == "temporary_trip_preference":
                classification = "temporary_constraint"
                overrides.append(
                    ContextualOverride(
                        user_id=user_id,
                        trip_id=trip_id,
                        attribute=ext.attribute,
                        long_term_value=old_val,
                        temporary_trip_value=ext.normalized_value,
                        reason_summary="Current-trip contextual override",
                    )
                )
            else:
                classification = "ambiguous"
                contradictions.append(
                    ContradictionReport(
                        attribute=ext.attribute,
                        existing_value=old_val,
                        new_value=ext.normalized_value,
                        classification=classification,
                        clarification_needed=True,
                        question=(
                            f"Your saved {ext.attribute} is {old_val}, but you mentioned {ext.normalized_value}. "
                            "Should I apply this only for this trip or update your long-term profile?"
                        ),
                    )
                )

    return contradictions, overrides


def build_clarifications(
    existing_memories: list[MemoryItem],
    contradictions: list[ContradictionReport],
    batch_clarifications: list[ClarificationQuestion],
    mandatory_fields: list[str] | None = None,
) -> list[ClarificationQuestion]:
    """Generate only necessary clarification questions, skipping already-confirmed fields."""
    mandatory = mandatory_fields or ["budget", "dates", "diet"]
    confirmed_fields = {m.field for m in existing_memories if m.confidence >= 0.7}
    questions: list[ClarificationQuestion] = []

    for c in contradictions:
        if c.clarification_needed and c.question:
            questions.append(
                ClarificationQuestion(
                    attribute=c.attribute,
                    reason="contradiction",
                    priority=1,
                    question=c.question,
                )
            )

    for q in batch_clarifications:
        if q.attribute not in confirmed_fields or q.reason != "missing_mandatory":
            questions.append(q)

    for mf in mandatory:
        if mf not in confirmed_fields and not any(q.attribute == mf for q in questions):
            questions.append(
                ClarificationQuestion(
                    attribute=mf,
                    reason="missing_mandatory",
                    priority=2,
                    question=f"What is your constraint for '{mf}' on this trip?",
                )
            )

    questions.sort(key=lambda item: item.priority)
    return questions


def explain_itinerary(
    gateway: Optional[ModelGateway],
    user_id: str,
    candidate: CandidateItinerary,
    memories: list[MemoryItem],
) -> tuple[ItineraryExplanation, bool]:
    """Generate a fact-grounded explanation; rejects and falls back if model fabricates facts."""

    def _deterministic_explanation(_dec: Any = None) -> ItineraryExplanation:
        facts = [
            GroundedFact(fact_type="price", value=candidate.total_cost_pp_usd),
            GroundedFact(fact_type="walking_km", value=candidate.max_daily_walk_km),
            GroundedFact(fact_type="step_free", value=candidate.all_step_free),
        ]
        summary = (
            f"'{candidate.title}' costs ${candidate.total_cost_pp_usd:.2f} per person, "
            f"has max daily walking of {candidate.max_daily_walk_km:.1f} km, "
            f"and step-free access is {candidate.all_step_free}."
        )
        return ItineraryExplanation(
            plan_id=candidate.plan_id,
            summary=summary,
            grounded_facts=facts,
            verified_against_candidate=True,
        )

    if gateway is None:
        return _deterministic_explanation(), True

    candidate_context = (
        f"Candidate plan_id={candidate.plan_id}, title={candidate.title}, "
        f"total_cost_pp_usd={candidate.total_cost_pp_usd}, "
        f"max_daily_walk_km={candidate.max_daily_walk_km}, "
        f"all_step_free={candidate.all_step_free}, tags={sorted(candidate.all_tags)}"
    )
    exp, used_fb, _resp = gateway.run_structured(
        user_id=user_id,
        purpose="itinerary_explanation",
        allowed_fields=["budget", "diet", "mobility", "interests", "dealbreakers"],
        memories=memories,
        user_text=candidate_context,
        system_prompt=ITINERARY_EXPLANATION_SYSTEM,
        schema_cls=ItineraryExplanation,
        deterministic_fallback=_deterministic_explanation,
    )
    if used_fb:
        return exp, True
    try:
        verified = verify_explanation_grounding(exp, candidate)
        return verified, False
    except ResponseValidationError:
        gateway.fallback_count += 1
        return _deterministic_explanation(), True
