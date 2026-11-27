"""Distributed Workload Identity (SPIFFE SVID-style JWT) & RFC 8693 OBO Token Exchange."""
from __future__ import annotations

import os
import time
import uuid
from typing import Any, Optional

import jwt
from pydantic import BaseModel, ConfigDict, Field

_WORKLOAD_JWT_SECRET = os.environ.get(
    "BOOKIT_WORKLOAD_JWT_SECRET",
    "dev-workload-jwt-secret-replace-with-spiffe-jwks",
).encode("utf-8")


class WorkloadIdentityError(PermissionError):
    """Raised when workload authentication, audience, scope, or replay check fails."""


class WorkloadClaims(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sub: str  # e.g. spiffe://bookit.local/pa/u1
    aud: str  # e.g. service://pa-u1
    scope: list[str]
    jti: str
    iat: float
    exp: float
    act: Optional[dict[str, Any]] = None


class WorkloadAuthRegistry:
    """Verifies workload JWTs with strict audience, scope, expiry, and replay-jti tracking."""

    def __init__(self, secret: Optional[bytes] = None) -> None:
        self._secret = secret or _WORKLOAD_JWT_SECRET
        self._seen_jtis: set[str] = set()

    def mint_token(
        self,
        spiffe_id: str,
        audience: str,
        scopes: list[str],
        ttl_s: int = 120,
        actor: Optional[dict[str, Any]] = None,
    ) -> str:
        now = time.time()
        payload: dict[str, Any] = {
            "iss": "spiffe://bookit.local/sts",
            "sub": spiffe_id,
            "aud": audience,
            "scope": scopes,
            "jti": uuid.uuid4().hex,
            "iat": now,
            "exp": now + ttl_s,
        }
        if actor is not None:
            payload["act"] = actor
        return jwt.encode(payload, self._secret, algorithm="HS256")

    def verify_token(
        self,
        token: str,
        expected_audience: str,
        required_scope: Optional[str] = None,
        enforce_replay: bool = True,
    ) -> WorkloadClaims:
        try:
            decoded = jwt.decode(
                token,
                self._secret,
                algorithms=["HS256"],
                audience=expected_audience,
                options={"require": ["sub", "aud", "exp", "jti", "iat"]},
            )
        except jwt.PyJWTError as exc:
            raise WorkloadIdentityError(f"WORKLOAD AUTH REJECT: {exc}") from exc

        jti = str(decoded["jti"])
        if enforce_replay and jti in self._seen_jtis:
            raise WorkloadIdentityError("WORKLOAD AUTH REJECT: Replayed token jti.")
        if enforce_replay:
            self._seen_jtis.add(jti)

        scopes = list(decoded.get("scope", []))
        if required_scope and required_scope not in scopes:
            raise WorkloadIdentityError(
                f"WORKLOAD AUTH REJECT: Missing required scope '{required_scope}'."
            )

        return WorkloadClaims(
            sub=decoded["sub"],
            aud=decoded["aud"],
            scope=scopes,
            jti=jti,
            iat=float(decoded["iat"]),
            exp=float(decoded["exp"]),
            act=decoded.get("act"),
        )

    def exchange_obo_token(
        self,
        subject_token: str,
        subject_expected_audience: str,
        actor_spiffe_id: str,
        target_audience: str,
        target_scopes: list[str],
        ttl_s: int = 60,
    ) -> str:
        """RFC 8693 On-Behalf-Of Token Exchange with nested actor (act) claim."""
        subj = self.verify_token(
            subject_token,
            expected_audience=subject_expected_audience,
            enforce_replay=False,
        )
        # Never allow hub orchestration token to mint unrestricted vault:raw_read scopes
        if "vault:raw_read" in target_scopes:
            raise WorkloadIdentityError("OBO REJECT: Hub/downstream tokens cannot request vault:raw_read.")
        return self.mint_token(
            spiffe_id=subj.sub,
            audience=target_audience,
            scopes=target_scopes,
            ttl_s=ttl_s,
            actor={"sub": actor_spiffe_id, "delegated_from": subj.sub},
        )
