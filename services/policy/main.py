"""Policy Enforcement Service (FastAPI + OPA-aligned Fail-Closed Decisions)."""
from __future__ import annotations

import uuid
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header
from pydantic import BaseModel, ConfigDict, Field

from services.common import SecurityHeadersAndTraceMiddleware, verify_bearer_workload
from shared.identity.workload import WorkloadAuthRegistry, WorkloadClaims


class PolicyEvalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal: str
    resource: str
    action: Literal["disclose", "read_vault", "create_hold_order", "execute_hold_payment"]
    trip_id: str
    requested_level: Literal["L0", "L1", "L2", "L3"] = "L1"
    purpose: str
    capability_id: Optional[str] = None
    verified_signoffs: int = 0
    verifier_verdict: Optional[str] = None


class PolicyEvalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["allow", "deny"]
    obligations: list[str] = Field(default_factory=list)
    policy_version: str = "2026.11.v1"
    decision_id: str
    reason_code: str


def create_policy_app(registry: WorkloadAuthRegistry) -> FastAPI:
    app = FastAPI(title="Bookit Policy Enforcement Service", version="1.0.0")
    app.add_middleware(SecurityHeadersAndTraceMiddleware)

    def _auth(
        authorization: Optional[str] = Header(default=None),
        x_service_name: Optional[str] = Header(default=None),
    ) -> WorkloadClaims:
        return verify_bearer_workload(
            registry, "service://policy", "policy:evaluate", authorization, x_service_name
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "policy"}

    @app.post("/v1/policy/evaluate", response_model=PolicyEvalDecision)
    def evaluate_policy(
        req: PolicyEvalRequest,
        _claims: WorkloadClaims = Depends(_auth),
    ) -> PolicyEvalDecision:
        did = f"pol_{uuid.uuid4().hex[:12]}"

        # Fail closed on Hub attempting direct vault reads
        if req.action == "read_vault" and "hub" in req.principal:
            return PolicyEvalDecision(
                decision="deny",
                decision_id=did,
                reason_code="HUB_VAULT_ACCESS_FORBIDDEN",
            )

        if req.action == "disclose":
            if not req.capability_id:
                return PolicyEvalDecision(
                    decision="deny",
                    decision_id=did,
                    reason_code="MISSING_CAPABILITY_TOKEN",
                )
            if req.requested_level == "L3":
                return PolicyEvalDecision(
                    decision="deny",
                    decision_id=did,
                    reason_code="DISCLOSURE_LEVEL_EXCEEDS_DEFAULT_CAP",
                )
            return PolicyEvalDecision(
                decision="allow",
                obligations=["audit_log_append", "gate_stamp_required"],
                decision_id=did,
                reason_code="DISCLOSURE_AUTHORIZED",
            )

        if req.action == "create_hold_order":
            if req.verifier_verdict != "PASS":
                return PolicyEvalDecision(
                    decision="deny",
                    decision_id=did,
                    reason_code="VERIFIER_PASS_REQUIRED",
                )
            return PolicyEvalDecision(
                decision="allow",
                obligations=["require_4_of_4_passkey_consent"],
                decision_id=did,
                reason_code="HOLD_AUTHORIZED",
            )

        if req.action == "execute_hold_payment":
            if req.verified_signoffs < 4:
                return PolicyEvalDecision(
                    decision="deny",
                    decision_id=did,
                    reason_code="INSUFFICIENT_HUMAN_SIGNOFFS",
                )
            return PolicyEvalDecision(
                decision="allow",
                obligations=["idempotency_key_required"],
                decision_id=did,
                reason_code="PAYMENT_AUTHORIZED",
            )

        return PolicyEvalDecision(decision="deny", decision_id=did, reason_code="FAIL_CLOSED_DEFAULT")

    return app
