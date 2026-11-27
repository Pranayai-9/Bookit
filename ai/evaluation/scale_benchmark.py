"""Group-Size Scaling Benchmark (2, 4, 8, 16 Participants) for Phase 6 Performance."""
from __future__ import annotations

import os
import time

from pydantic import BaseModel, ConfigDict

from contracts.models import ActivitySlot, CandidateItinerary, FieldCategory, MemoryItem, MemoryTier, ScoreRequest, Sensitivity
from gate.gate import AuditLog
from gate.policy import DisclosurePolicy
from negotiation.aggregate import aggregate
from pa.agent import PersonalAgent
from vault.crypto import EnvelopeKMS
from vault.store import TieredMemoryVault


class ScaleBenchmarkPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group_size: int
    total_latency_ms: float
    per_pa_avg_ms: float
    nsw_winner: str | None


def run_group_scale_benchmark(tmp_dir: str, group_sizes: list[int] | None = None) -> list[ScaleBenchmarkPoint]:
    sizes = group_sizes or [2, 4, 8, 16]
    kms = EnvelopeKMS(os.urandom(32))
    candidates = [
        CandidateItinerary(
            plan_id=f"plan_{i}",
            title=f"Goa Option {i}",
            flight_cost_pp_usd=4500.0 + i * 500,
            hotel_cost_pp_usd=3500.0,
            hotel_tags=["vegan-friendly"],
            activities=[
                ActivitySlot(
                    day=1, start_hour=10.0, end_hour=12.0, poi_name="Beach",
                    open_hour=8.0, close_hour=18.0, walking_km=1.0, step_free_access=True,
                    tags=["foodie"], cost_per_person_usd=500.0,
                )
            ],
        )
        for i in range(3)
    ]

    points: list[ScaleBenchmarkPoint] = []
    for n in sizes:
        pas: list[PersonalAgent] = []
        audit = AuditLog(os.path.join(tmp_dir, f"audit_{n}.jsonl"))
        for i in range(n):
            uid = f"u{i+1}"
            v = TieredMemoryVault(os.path.join(tmp_dir, f"v_{n}"), uid, kms)
            v.crypto.unlock_session(ttl_s=120)
            v.put(
                uid,
                MemoryItem(
                    id=f"{uid}-b", owner_id=uid, tier=MemoryTier.SEMANTIC, field="budget",
                    category=FieldCategory.BUDGET, text="Budget 15000", structured_value=15000.0,
                    sensitivity=Sensitivity.PERSONAL,
                ),
            )
            pas.append(PersonalAgent(uid, v, DisclosurePolicy(uid), audit))

        t0 = time.perf_counter()
        req = ScoreRequest(trip_id=f"bench_{n}", round_num=1, candidates=candidates)
        U: dict[str, list[float | None]] = {c.plan_id: [] for c in candidates}
        for pa in pas:
            sc = pa.score_candidates(req)
            for c in candidates:
                U[c.plan_id].append(sc.plan_scores[c.plan_id])
        agg = aggregate(U)
        total_ms = (time.perf_counter() - t0) * 1000.0
        points.append(
            ScaleBenchmarkPoint(
                group_size=n,
                total_latency_ms=round(total_ms, 2),
                per_pa_avg_ms=round(total_ms / n, 2),
                nsw_winner=agg["winner"]["option_id"] if agg["winner"] else None,
            )
        )
    return points
