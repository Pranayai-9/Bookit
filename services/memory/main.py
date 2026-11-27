"""Dedicated Encrypted Memory Persistence Service (Strict Owner/PA Isolation)."""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict

from db.models import MemoryRecordRow
from db.session import DatabaseSessionManager
from services.common import SecurityHeadersAndTraceMiddleware, verify_bearer_workload
from shared.identity.workload import WorkloadAuthRegistry, WorkloadClaims


class EncryptedMemoryWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    owner_id: str
    tier: str
    field: str
    sensitivity: str
    kek_version: int = 1
    nonce_hex: str
    ciphertext_hex: str


def create_memory_app(registry: WorkloadAuthRegistry, db: DatabaseSessionManager) -> FastAPI:
    app = FastAPI(title="Bookit Memory Persistence Service", version="1.0.0")
    app.add_middleware(SecurityHeadersAndTraceMiddleware)

    def _auth(
        authorization: Optional[str] = Header(default=None),
        x_service_name: Optional[str] = Header(default=None),
    ) -> WorkloadClaims:
        return verify_bearer_workload(
            registry, "service://memory", "memory:owner_access", authorization, x_service_name
        )

    def _assert_pa_matches_owner(claims: WorkloadClaims, owner_id: str) -> None:
        expected_spiffe = f"spiffe://bookit.local/pa/{owner_id}"
        if claims.sub != expected_spiffe:
            raise HTTPException(
                status_code=403,
                detail=f"MEMORY SERVICE DENY: Caller '{claims.sub}' cannot access '{owner_id}' records.",
            )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "memory"}

    @app.post("/v1/memory/put")
    def put_memory(
        req: EncryptedMemoryWrite,
        claims: WorkloadClaims = Depends(_auth),
    ) -> dict[str, str]:
        _assert_pa_matches_owner(claims, req.owner_id)
        with db.tenant_session(req.owner_id) as session:
            db.put_memory(
                session,
                MemoryRecordRow(
                    id=req.id,
                    owner_id=req.owner_id,
                    tier=req.tier,
                    field=req.field,
                    sensitivity=req.sensitivity,
                    kek_version=req.kek_version,
                    nonce=bytes.fromhex(req.nonce_hex),
                    ciphertext=bytes.fromhex(req.ciphertext_hex),
                ),
            )
        return {"status": "stored", "id": req.id}

    @app.get("/v1/memory/{owner_id}")
    def list_memories(
        owner_id: str,
        claims: WorkloadClaims = Depends(_auth),
    ) -> dict[str, list[dict]]:
        _assert_pa_matches_owner(claims, owner_id)
        with db.tenant_session(owner_id) as session:
            rows = db.list_memories(session, requested_owner_id=owner_id)
            return {
                "owner_id": owner_id,
                "records": [
                    {"id": r.id, "field": r.field, "tier": r.tier, "sensitivity": r.sensitivity}
                    for r in rows
                ],
            }

    return app
