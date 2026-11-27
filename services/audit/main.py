"""Audit & KMS-Anchored Checkpoint Service."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict

from kms.base import BaseKMS
from services.common import SecurityHeadersAndTraceMiddleware, verify_bearer_workload
from shared.identity.workload import WorkloadAuthRegistry, WorkloadClaims


class AuditAppendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    action: str
    trip_id: str
    level: int


class AuditCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str
    chain_head_hash: str
    signature_hex: str
    event_count: int
    created_at: float


def create_audit_app(registry: WorkloadAuthRegistry, kms: BaseKMS) -> FastAPI:
    app = FastAPI(title="Bookit Audit & Checkpoint Service", version="1.0.0")
    app.add_middleware(SecurityHeadersAndTraceMiddleware)

    events: list[dict] = []
    checkpoints: list[AuditCheckpoint] = []

    def _auth(
        authorization: Optional[str] = Header(default=None),
        x_service_name: Optional[str] = Header(default=None),
    ) -> WorkloadClaims:
        return verify_bearer_workload(
            registry, "service://audit", "audit:write", authorization, x_service_name
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "audit"}

    @app.post("/v1/audit/events")
    def append_event(req: AuditAppendRequest, _claims: WorkloadClaims = Depends(_auth)) -> dict:
        prev_hash = events[-1]["entry_hash"] if events else "0" * 64
        body = {
            "ts": time.time(),
            "agent_id": req.agent_id,
            "action": req.action,
            "trip_id": req.trip_id,
            "level": req.level,
            "prev_hash": prev_hash,
        }
        entry_hash = hashlib.sha256(
            json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        rec = {**body, "entry_hash": entry_hash}
        events.append(rec)
        return {"entry_hash": entry_hash, "event_count": len(events)}

    @app.post("/v1/audit/checkpoint", response_model=AuditCheckpoint)
    def create_checkpoint(_claims: WorkloadClaims = Depends(_auth)) -> AuditCheckpoint:
        head = events[-1]["entry_hash"] if events else "0" * 64
        sig = kms.sign_checkpoint(head)
        cp = AuditCheckpoint(
            checkpoint_id=f"cp_{uuid.uuid4().hex[:10]}",
            chain_head_hash=head,
            signature_hex=sig,
            event_count=len(events),
            created_at=time.time(),
        )
        checkpoints.append(cp)
        return cp

    @app.post("/v1/audit/checkpoint/verify")
    def verify_checkpoint(cp: AuditCheckpoint) -> dict[str, bool]:
        if not kms.verify_checkpoint(cp.chain_head_hash, cp.signature_hex):
            raise HTTPException(status_code=400, detail="CHECKPOINT TAMPER DETECTED: Invalid KMS signature.")
        return {"verified": True}

    return app
