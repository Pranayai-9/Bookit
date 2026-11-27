"""Structured AI output schemas for Preference Extraction, Context, Contradictions & Explanations."""
from __future__ import annotations

import time
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from contracts.models import Sensitivity

SourceType = Literal[
    "explicit_instruction",
    "confirmed_preference",
    "inferred_preference",
    "temporary_trip_preference",
    "uncertain_interpretation",
]


class PreferenceExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    category: str
    attribute: str
    normalized_value: str | float | int | bool | list[str]
    confidence: float = Field(ge=0.0, le=1.0)
    source_type: SourceType
    evidence_reference: str
    sensitivity_level: Sensitivity = Sensitivity.PERSONAL
    expires_at: Optional[float] = None
    requires_confirmation: bool = False


class ExtractionBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extractions: list[PreferenceExtraction] = Field(default_factory=list)
    clarifications: list[ClarificationQuestion] = Field(default_factory=list)


class ContextualOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    trip_id: str
    attribute: str
    long_term_value: Any = None
    temporary_trip_value: Any
    reason_summary: str
    created_at: float = Field(default_factory=time.time)


class ContradictionReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attribute: str
    existing_value: Any
    new_value: Any
    classification: Literal["intentional_change", "temporary_constraint", "ambiguous"]
    clarification_needed: bool
    question: Optional[str] = None


class ClarificationQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attribute: str
    reason: Literal["missing_mandatory", "contradiction", "uncertain_high_impact", "ranking_impact"]
    priority: int = Field(ge=1, le=5)
    question: str


class GroundedFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_type: Literal["price", "walking_km", "step_free", "tag", "time_window"]
    value: str | float | bool


class ItineraryExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    summary: str
    grounded_facts: list[GroundedFact] = Field(default_factory=list)
    verified_against_candidate: bool = False
