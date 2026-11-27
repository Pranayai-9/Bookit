"""Top-3 Multiplayer Itinerary Builder & Versioned Group Negotiation Proposals."""
from __future__ import annotations

import hashlib
import time
import uuid
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from contracts.models import ActivitySlot, CandidateItinerary, ScoreRequest
from negotiation.aggregate import aggregate
from negotiation.feasibility import validate_itinerary_feasibility
from pa.agent import PersonalAgent
from travel.schemas.models import Accommodation, ActivityOption, FlightOffer


class GroupProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal_id: str
    trip_id: str
    version: int = 1
    created_at: float = Field(default_factory=time.time)
    source_agent: str = "hub"
    provenance: str = "nash_social_welfare"
    expiry: float = Field(default_factory=lambda: time.time() + 3600)
    status: Literal["PROPOSED", "APPROVED", "REJECTED", "SUPERSEDED"] = "PROPOSED"
    tier_label: Literal["OPTION_A_BUDGET", "OPTION_B_BALANCED", "OPTION_C_SATISFACTION"]
    itinerary: CandidateItinerary
    snapshot_hash: str
    total_group_cost: float
    per_person_cost: float
    nsw_score: float
    least_misery: float
    individual_scores: dict[str, Optional[float]]


def build_top3_proposals(
    trip_id: str,
    headcount: int,
    flights: list[FlightOffer],
    stays: list[Accommodation],
    activities: list[ActivityOption],
    pas: dict[str, PersonalAgent],
    version: int = 1,
) -> list[GroupProposal]:
    """Construct up to 3 feasible provider-backed alternatives and rank via NSW + Least Misery."""
    candidates: list[CandidateItinerary] = []
    act_slots = []
    for idx, a in enumerate(activities[:2]):
        start_h = max(a.open_hour, 10.0 + idx * 3.0)
        act_slots.append(
            ActivitySlot(
                day=1,
                start_hour=start_h,
                end_hour=min(a.close_hour, start_h + a.duration_hours),
                poi_name=a.name,
                open_hour=a.open_hour,
                close_hour=a.close_hour,
                walking_km=1.2,
                step_free_access=a.step_free_access,
                tags=a.tags,
                cost_per_person_usd=a.price_pp,
            )
        )

    for f_idx, flt in enumerate(flights[:2]):
        for s_idx, sty in enumerate(stays[:2]):
            pid = f"prop_{flt.offer_id}_{sty.accommodation_id}"
            cand = CandidateItinerary(
                plan_id=pid,
                title=f"{flt.airline} + {sty.name}",
                flight_cost_pp_usd=round(flt.total_price / max(1, headcount), 2),
                hotel_cost_pp_usd=round(sty.total_price / max(1, headcount), 2),
                hotel_tags=sty.amenities,
                activities=act_slots if (f_idx + s_idx) > 0 else act_slots[:1],
            )
            ok, _errs = validate_itinerary_feasibility(cand)
            if ok:
                candidates.append(cand)

    if not candidates:
        return []

    req = ScoreRequest(trip_id=trip_id, round_num=version, candidates=candidates)
    scores_by_pa: dict[str, dict[str, float]] = {}
    for uid, pa in pas.items():
        try:
            payload = pa.score_candidates(req)
            scores_by_pa[uid] = payload.plan_scores
        except Exception:
            scores_by_pa[uid] = {}

    U: dict[str, list[Optional[float]]] = {
        c.plan_id: [scores_by_pa[uid].get(c.plan_id) for uid in pas]
        for c in candidates
    }
    agg = aggregate(U, alpha=0.5, equity_floor=0.40)

    cand_map = {c.plan_id: c for c in candidates}
    ranked_rows = agg["rankings"][:3]
    labels: list[Literal["OPTION_A_BUDGET", "OPTION_B_BALANCED", "OPTION_C_SATISFACTION"]] = [
        "OPTION_C_SATISFACTION",
        "OPTION_B_BALANCED",
        "OPTION_A_BUDGET",
    ]
    # Also identify lowest budget candidate for OPTION_A_BUDGET if 3 exist
    proposals: list[GroupProposal] = []
    for idx, row in enumerate(ranked_rows):
        c = cand_map[row["option_id"]]
        snap = hashlib.sha256(c.model_dump_json().encode("utf-8")).hexdigest()
        pp = round(c.total_cost_pp_usd, 2)
        proposals.append(
            GroupProposal(
                proposal_id=f"gp_{uuid.uuid4().hex[:10]}",
                trip_id=trip_id,
                version=version,
                tier_label=labels[idx % len(labels)],
                itinerary=c,
                snapshot_hash=snap,
                total_group_cost=round(pp * headcount, 2),
                per_person_cost=pp,
                nsw_score=row["nash"],
                least_misery=row["least_misery"],
                individual_scores={uid: scores_by_pa[uid].get(c.plan_id) for uid in pas},
            )
        )
    return proposals
