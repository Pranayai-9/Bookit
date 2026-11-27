"""Independent Personal Agent FastAPI Service (PA_i <-> Hub ONLY)."""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict

from contracts.models import (
    BlindedScorePayload,
    PreferenceProposal,
    PreferenceQuery,
    RelaxationOption,
    RelaxationResponse,
    ScoreRequest,
)
from pa.agent import PersonalAgent
from services.common import SecurityHeadersAndTraceMiddleware, verify_bearer_workload
from shared.identity.workload import WorkloadAuthRegistry, WorkloadClaims


class RelaxRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    menu: list[RelaxationOption]


def create_pa_app(
    agent_id: str,
    pa: PersonalAgent,
    registry: WorkloadAuthRegistry,
) -> FastAPI:
    app = FastAPI(title=f"Bookit Personal Agent ({agent_id})", version="1.0.0")
    app.add_middleware(SecurityHeadersAndTraceMiddleware)
    expected_aud = f"service://pa-{agent_id}"

    def _auth_hub_only(
        authorization: Optional[str] = Header(default=None),
        x_service_name: Optional[str] = Header(default=None),
    ) -> WorkloadClaims:
        claims = verify_bearer_workload(
            registry, expected_aud, "pa:orchestrate", authorization, x_service_name
        )
        # Enforce strict Hub-and-Spoke: ONLY Hub may call a PA; PA-to-PA is forbidden!
        if claims.sub != "spiffe://bookit.local/hub":
            raise HTTPException(
                status_code=403,
                detail=f"TOPOLOGY VIOLATION: Caller '{claims.sub}' forbidden; only Hub may invoke PA.",
            )
        return claims

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": f"pa-{agent_id}"}

    @app.post("/v1/pa/query", response_model=PreferenceProposal)
    def handle_query(
        query: PreferenceQuery,
        _claims: WorkloadClaims = Depends(_auth_hub_only),
    ) -> PreferenceProposal:
        return pa.handle_query(query)

    @app.post("/v1/pa/score", response_model=BlindedScorePayload)
    def score_candidates(
        req: ScoreRequest,
        budget_multiplier: float = 1.0,
        _claims: WorkloadClaims = Depends(_auth_hub_only),
    ) -> BlindedScorePayload:
        return pa.score_candidates(req, budget_multiplier=budget_multiplier)

    @app.post("/v1/pa/relax", response_model=RelaxationResponse)
    def evaluate_relaxation(
        req: RelaxRequest,
        _claims: WorkloadClaims = Depends(_auth_hub_only),
    ) -> RelaxationResponse:
        return pa.evaluate_relaxation(req.trip_id, req.menu)

    return app
