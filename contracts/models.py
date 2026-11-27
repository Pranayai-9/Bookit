"""Typed message contracts and schemas — single source of truth across all phases."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from enum import Enum, IntEnum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Ephemeral process-local HMAC key for gate-stamping FieldAnswers.
# Prevents any component from bypassing gate/gate.py to construct a PreferenceProposal.
_GATE_STAMP_SECRET = os.environ.get(
    "TRIP_MESH_GATE_STAMP_SECRET",
    "dev-ephemeral-gate-stamp-key-do-not-bypass",
).encode("utf-8")


class Disclosure(IntEnum):
    L0_NONE = 0
    L1_FEASIBILITY = 1
    L2_BUCKET = 2
    L3_EXACT = 3


class Sensitivity(str, Enum):
    PUBLIC = "public"
    PERSONAL = "personal"
    SENSITIVE = "sensitive"
    SECRET = "secret"


class SocialContext(str, Enum):
    FAMILY = "family"
    FRIENDS = "friends"
    COLLEAGUES = "colleagues"


class MemoryTier(str, Enum):
    WORKING = "working"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROFILE = "profile"


class PreferenceTier(str, Enum):
    MUST = "must"
    PREFER = "prefer"
    AVOID = "avoid"
    REJECT = "reject"


class LockState(str, Enum):
    LOCKED = "locked"
    UNLOCKED_SESSION = "unlocked_session"
    UNLOCKED_FOR_TRIP = "unlocked_for_trip"
    REVOKED = "revoked"


class FieldCategory(str, Enum):
    BUDGET = "budget"
    DATES = "dates"
    DIET = "diet"
    MOBILITY = "mobility"
    INTERESTS = "interests"
    DEALBREAKERS = "dealbreakers"
    HEALTH = "health"
    FINANCE = "finance"
    RELIGION = "religion"
    RELATIONSHIP = "relationship"
    GENERAL = "general"


class MemoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    owner_id: str
    tier: MemoryTier
    field: str
    category: FieldCategory = FieldCategory.GENERAL
    text: str
    structured_value: Optional[str | float | int | bool | list[str] | dict[str, Any]] = None
    preference_tier: PreferenceTier = PreferenceTier.PREFER
    tags: list[str] = Field(default_factory=list)
    sensitivity: Sensitivity = Sensitivity.PERSONAL
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    created_at: float = Field(default_factory=time.time)
    last_used: float = Field(default_factory=time.time)
    ttl_s: Optional[int] = None
    source: str = "user"
    embedding: Optional[list[float]] = None


class PreferenceQuery(BaseModel):
    """Hub -> Personal Agent query."""
    model_config = ConfigDict(extra="forbid")

    query_id: str
    trip_id: str
    requester: Literal["orchestrator"] = "orchestrator"
    purpose: str
    fields: list[str]
    max_level: Disclosure
    social_context: SocialContext
    deadline_s: int = 20


def compute_gate_stamp(
    field: str,
    level: Disclosure,
    value: Optional[str | float | bool | list[str]],
    redacted: bool,
) -> str:
    """Compute a deterministic HMAC stamp proving a FieldAnswer passed through gate()."""
    canonical = json.dumps(
        {"field": field, "level": int(level), "value": value, "redacted": redacted},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hmac.new(_GATE_STAMP_SECRET, canonical, hashlib.sha256).hexdigest()


class FieldAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    level: Disclosure
    value: Optional[str | float | bool | list[str]] = None
    redacted: bool = False
    gate_stamp: Optional[str] = Field(default=None, repr=False)


class PreferenceProposal(BaseModel):
    """Personal Agent -> Hub (ONLY allowed outbound preference payload)."""
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    query_id: str
    hard_constraints: list[FieldAnswer]
    soft_utilities: dict[str, float] = Field(default_factory=dict)
    audit_ref: str

    @model_validator(mode="after")
    def verify_all_answers_gated(self) -> "PreferenceProposal":
        for ans in self.hard_constraints:
            if not ans.gate_stamp:
                raise ValueError(
                    f"SECURITY REJECT: FieldAnswer '{ans.field}' lacks a Disclosure Gate stamp."
                )
            expected = compute_gate_stamp(ans.field, ans.level, ans.value, ans.redacted)
            if not hmac.compare_digest(ans.gate_stamp, expected):
                raise ValueError(
                    f"SECURITY REJECT: FieldAnswer '{ans.field}' has an invalid or tampered gate stamp."
                )
        return self


class CandidateOption(BaseModel):
    """Hub -> PA for scoring (Phase 2)."""
    model_config = ConfigDict(extra="forbid")

    option_id: str
    summary: dict[str, Any]


class ConsentDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    option_id: str
    decision: Literal["approve", "reject", "relax"]
    relax_dims: list[str] = Field(default_factory=list)


class AuditRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts: float
    agent_id: str
    query_id: str
    field: str
    level_released: Disclosure
    purpose: str
    decision: Literal["allow", "redact", "deny"]
    prev_hash: str
    entry_hash: str


# ---------------------------------------------------------------------------
# Phase 2 Contracts: Orchestration, Blinded Scoring, Consensus & Booking Saga
# ---------------------------------------------------------------------------


class ReasonCode(str, Enum):
    PRICE = "PRICE"
    DIET = "DIET"
    MOBILITY = "MOBILITY"
    TIME = "TIME"
    VIBE = "VIBE"
    UNKNOWN = "UNKNOWN"


class OpaqueHint(str, Enum):
    LOWER_TOTAL_COST = "lower_total_cost"
    REDUCE_DAILY_WALKING = "reduce_daily_walking"
    REQUIRE_STEP_FREE_ACCESS = "require_step_free_access"
    ADD_CULINARY_OPTION = "add_culinary_option"
    ADD_NIGHTLIFE_OR_ADVENTURE = "add_nightlife_or_adventure"
    SLOWER_DAILY_PACE = "slower_daily_pace"


class TripBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    organizer_id: str
    destination: str
    dates_window: str
    origin_cities: list[str]
    rough_budget_band: str
    vibe: str
    headcount: int = 4
    social_context: SocialContext = SocialContext.FRIENDS
    weights: Optional[dict[str, float]] = None


class ActivitySlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: int
    start_hour: float
    end_hour: float
    poi_name: str
    open_hour: float
    close_hour: float
    walking_km: float
    step_free_access: bool
    tags: list[str] = Field(default_factory=list)
    cost_per_person_usd: float


class CandidateItinerary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    title: str
    flight_cost_pp_usd: float
    hotel_cost_pp_usd: float
    hotel_tags: list[str] = Field(default_factory=list)
    activities: list[ActivitySlot] = Field(default_factory=list)

    @property
    def total_cost_pp_usd(self) -> float:
        return self.flight_cost_pp_usd + self.hotel_cost_pp_usd + sum(
            a.cost_per_person_usd for a in self.activities
        )

    @property
    def max_daily_walk_km(self) -> float:
        days = {a.day for a in self.activities}
        return max(
            (sum(a.walking_km for a in self.activities if a.day == d) for d in days),
            default=0.0,
        )

    @property
    def all_step_free(self) -> bool:
        return all(a.step_free_access for a in self.activities)

    @property
    def all_tags(self) -> set[str]:
        return set(self.hotel_tags) | {t for a in self.activities for t in a.tags}


class ScoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    round_num: int
    candidates: list[CandidateItinerary]


class BlindedScorePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    plan_scores: dict[str, float]
    hard_veto_plans: list[str] = Field(default_factory=list)
    reason_codes: dict[str, ReasonCode] = Field(default_factory=dict)
    opaque_hints: list[OpaqueHint] = Field(default_factory=list)


class RelaxationOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relax_id: str
    description: str
    dimension: Literal["budget", "dates", "walking", "region"]
    delta: float


class RelaxationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    accepted_relax_ids: list[str] = Field(default_factory=list)


class GroupStateGraph(BaseModel):
    """Compact orchestrator state — contains ONLY gated/blinded data, zero raw memory."""
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    members: list[str]
    social_context: SocialContext
    hard_constraints: dict[str, list[FieldAnswer]] = Field(default_factory=dict)
    candidate_ids: list[str] = Field(default_factory=list)
    utility_matrix: dict[str, dict[str, Optional[float]]] = Field(default_factory=dict)
    negotiation_log: list[dict[str, Any]] = Field(default_factory=list)
    chosen_option_id: Optional[str] = None
    compromise_note: Optional[str] = None


class BookingHold(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hold_id: str
    vendor: Literal["flight", "hotel"]
    option_id: str
    amount_usd: float
    status: Literal["HELD", "COMMITTED", "CANCELLED"]


class BookingReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    option_id: str
    status: Literal["CONFIRMED", "ROLLED_BACK", "ABORTED_NO_CONSENT"]
    holds: list[BookingHold] = Field(default_factory=list)
    idempotency_keys: list[str] = Field(default_factory=list)
    error: Optional[str] = None
