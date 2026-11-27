"""Stateless Group Orchestrator FastAPI Service (calls PA_i over authenticated HTTP/ASGI)."""
from __future__ import annotations

from typing import Any, Callable, Optional

import httpx
from fastapi import Depends, FastAPI, Header
from pydantic import BaseModel, ConfigDict

from contracts.models import (
    BlindedScorePayload,
    BookingReceipt,
    ConsentDecision,
    GroupStateGraph,
    PreferenceProposal,
    PreferenceQuery,
    RelaxationOption,
    RelaxationResponse,
    ScoreRequest,
    TripBrief,
)
from db.durable_saga import DurableBookingWorkflow
from hub.orchestrator import GroupOrchestrator
from integrations.vendors import MockVendorGateway
from services.common import SecurityHeadersAndTraceMiddleware, verify_bearer_workload
from shared.identity.workload import WorkloadAuthRegistry, WorkloadClaims


class HubTripRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brief: TripBrief
    raw_vendor_offers: list[dict[str, Any]]
    consents_approved: bool = True


def create_hub_app(
    registry: WorkloadAuthRegistry,
    pa_clients: dict[str, httpx.AsyncClient],
    workflow: DurableBookingWorkflow,
    gateway: Optional[MockVendorGateway] = None,
) -> FastAPI:
    app = FastAPI(title="Bookit Group Orchestrator (Hub)", version="1.0.0")
    app.add_middleware(SecurityHeadersAndTraceMiddleware)
    vendor_gw = gateway or MockVendorGateway()

    def _auth_gateway(
        authorization: Optional[str] = Header(default=None),
        x_service_name: Optional[str] = Header(default=None),
    ) -> WorkloadClaims:
        return verify_bearer_workload(
            registry, "service://hub", "hub:orchestrate", authorization, x_service_name
        )

    def _make_remote_endpoints() -> dict[str, dict[str, Callable]]:
        endpoints: dict[str, dict[str, Callable]] = {}
        for uid, client in pa_clients.items():
            aud = f"service://pa-{uid}"

            async def _hq(q: PreferenceQuery, _c=client, _aud=aud) -> PreferenceProposal:
                tok = registry.mint_token("spiffe://bookit.local/hub", _aud, ["pa:orchestrate"])
                r = await _c.post(
                    "/v1/pa/query",
                    json=q.model_dump(),
                    headers={"Authorization": f"Bearer {tok}"},
                )
                r.raise_for_status()
                return PreferenceProposal.model_validate(r.json())

            async def _sc(req: ScoreRequest, bm: float = 1.0, _c=client, _aud=aud) -> BlindedScorePayload:
                tok = registry.mint_token("spiffe://bookit.local/hub", _aud, ["pa:orchestrate"])
                r = await _c.post(
                    f"/v1/pa/score?budget_multiplier={bm}",
                    json=req.model_dump(),
                    headers={"Authorization": f"Bearer {tok}"},
                )
                r.raise_for_status()
                return BlindedScorePayload.model_validate(r.json())

            async def _er(trip_id: str, menu: list[RelaxationOption], _c=client, _aud=aud) -> RelaxationResponse:
                tok = registry.mint_token("spiffe://bookit.local/hub", _aud, ["pa:orchestrate"])
                r = await _c.post(
                    "/v1/pa/relax",
                    json={"trip_id": trip_id, "menu": [m.model_dump() for m in menu]},
                    headers={"Authorization": f"Bearer {tok}"},
                )
                r.raise_for_status()
                return RelaxationResponse.model_validate(r.json())

            async def _sign(oid: str, _uid=uid) -> ConsentDecision:
                return ConsentDecision(agent_id=_uid, option_id=oid, decision="approve")

            endpoints[uid] = {
                "handle_query": _hq,
                "score_candidates": _sc,
                "evaluate_relaxation": _er,
                "sign_consent": _sign,
            }
        return endpoints

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "hub"}

    @app.post("/v1/hub/trips")
    async def orchestrate_trip(
        req: HubTripRequest,
        _claims: WorkloadClaims = Depends(_auth_gateway),
    ) -> dict[str, Any]:
        saga_id = f"saga_{req.brief.trip_id}"
        workflow.create_saga(saga_id, req.brief.trip_id, "pending")
        workflow.transition(saga_id, "VALIDATING")
        workflow.transition(saga_id, "DISCLOSURE_PENDING")

        orch = GroupOrchestrator(_make_remote_endpoints(), vendor_gw, timeout_s=5.0)
        gsg, receipt = await orch.run_trip(req.brief, req.raw_vendor_offers)

        workflow.transition(saga_id, "DISCLOSURE_COMPLETE")
        workflow.transition(saga_id, "PROPOSAL_AGGREGATION")
        workflow.transition(saga_id, "ITINERARY_READY", {"chosen_option_id": gsg.chosen_option_id})

        if receipt and receipt.status == "CONFIRMED":
            workflow.transition(saga_id, "CONSENT_PENDING")
            workflow.transition(saga_id, "BOOKING_PENDING")
            workflow.transition(saga_id, "BOOKING_COMPLETE", receipt.model_dump())

        return {
            "saga_id": saga_id,
            "gsg": gsg.model_dump(),
            "receipt": receipt.model_dump() if receipt else None,
        }

    return app
