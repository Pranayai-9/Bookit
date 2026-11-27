"""Response Validator: schema validation + anti-fabrication grounding checks."""
from __future__ import annotations

from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

from ai.models.schemas import ItineraryExplanation
from contracts.models import CandidateItinerary

T = TypeVar("T", bound=BaseModel)


class ResponseValidationError(ValueError):
    """Raised when model output fails schema or factual-grounding validation."""


def validate_structured_output(raw_obj: object, schema_cls: Type[T]) -> T:
    try:
        return schema_cls.model_validate(raw_obj)
    except ValidationError as exc:
        raise ResponseValidationError(f"Schema validation failed for {schema_cls.__name__}: {exc}") from exc


def verify_explanation_grounding(
    explanation: ItineraryExplanation,
    candidate: CandidateItinerary,
) -> ItineraryExplanation:
    """Reject model-generated fabricated prices, walking distances, or tags."""
    if explanation.plan_id != candidate.plan_id:
        raise ResponseValidationError(
            f"Plan ID mismatch: explanation '{explanation.plan_id}' != candidate '{candidate.plan_id}'."
        )

    for fact in explanation.grounded_facts:
        if fact.fact_type == "price":
            if not isinstance(fact.value, (int, float)) or abs(float(fact.value) - candidate.total_cost_pp_usd) > 0.01:
                raise ResponseValidationError(
                    f"Fabricated price fact {fact.value}; actual candidate total is {candidate.total_cost_pp_usd}."
                )
        elif fact.fact_type == "walking_km":
            if not isinstance(fact.value, (int, float)) or abs(float(fact.value) - candidate.max_daily_walk_km) > 0.05:
                raise ResponseValidationError(
                    f"Fabricated walking_km fact {fact.value}; actual max is {candidate.max_daily_walk_km}."
                )
        elif fact.fact_type == "step_free":
            if bool(fact.value) != candidate.all_step_free:
                raise ResponseValidationError(
                    f"Fabricated step_free fact {fact.value}; actual is {candidate.all_step_free}."
                )
        elif fact.fact_type == "tag":
            if str(fact.value).lower() not in candidate.all_tags:
                raise ResponseValidationError(
                    f"Fabricated tag '{fact.value}' not in candidate tags {sorted(candidate.all_tags)}."
                )

    return explanation.model_copy(update={"verified_against_candidate": True})
