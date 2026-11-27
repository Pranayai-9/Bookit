"""Capability Tokens (macaroon-style caveats) for Zero-Trust Hub <-> PA Authorization."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import uuid

from pydantic import BaseModel, ConfigDict

from contracts.models import Disclosure

_CAP_SECRET = os.environ.get(
    "TRIP_MESH_CAPABILITY_SECRET",
    "dev-capability-token-secret-replace-with-kms",
).encode("utf-8")


class CapabilityToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_id: str
    agent_id: str
    trip_id: str
    allowed_fields: list[str]
    max_level: Disclosure
    expires_at: float
    query_budget: int = 3
    signature: str


def _sign_body(body: dict) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(_CAP_SECRET, canonical, hashlib.sha256).hexdigest()


def mint_capability_token(
    agent_id: str,
    trip_id: str,
    allowed_fields: list[str],
    max_level: Disclosure,
    ttl_s: int = 900,
    query_budget: int = 3,
) -> CapabilityToken:
    body = {
        "token_id": f"cap_{uuid.uuid4().hex[:12]}",
        "agent_id": agent_id,
        "trip_id": trip_id,
        "allowed_fields": sorted(set(allowed_fields)),
        "max_level": int(max_level),
        "expires_at": time.time() + ttl_s,
        "query_budget": query_budget,
    }
    return CapabilityToken(**body, signature=_sign_body(body))


def verify_capability_token(
    token: CapabilityToken,
    agent_id: str,
    trip_id: str,
    requested_fields: list[str],
    requested_level: Disclosure,
) -> None:
    """Verify cryptographic signature, expiry, caveats, and field/level bounds."""
    body = token.model_dump(exclude={"signature"})
    expected_sig = _sign_body(body)
    if not hmac.compare_digest(token.signature, expected_sig):
        raise PermissionError("CAPABILITY REJECT: Invalid token signature.")
    if time.time() > token.expires_at:
        raise PermissionError("CAPABILITY REJECT: Token expired.")
    if token.agent_id != agent_id:
        raise PermissionError("CAPABILITY REJECT: Agent ID mismatch.")
    if token.trip_id != trip_id:
        raise PermissionError("CAPABILITY REJECT: Trip ID mismatch.")
    if int(requested_level) > int(token.max_level):
        raise PermissionError(
            f"CAPABILITY REJECT: Requested level {requested_level} exceeds token max_level {token.max_level}."
        )
    disallowed = set(requested_fields) - set(token.allowed_fields)
    if disallowed:
        raise PermissionError(
            f"CAPABILITY REJECT: Fields {sorted(disallowed)} not permitted by token caveats."
        )
