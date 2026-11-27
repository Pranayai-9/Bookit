"""External API Gateway (Strict CORS, Rate Limiting, Passkey Auth & Transaction-Bound Consent)."""
from __future__ import annotations

import base64
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict

from services.common import SecurityHeadersAndTraceMiddleware, SlidingWindowRateLimiter
from shared.identity.passkey import PasskeyConsentService


class PasskeyRegisterVerifyReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str
    challenge: str
    public_key_b64: str


class PasskeyLoginVerifyReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str
    challenge: str
    signature_b64: str


class ConsentRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    itinerary_snapshot_hash: str
    vendor_offer_id: str
    price_amount: float
    currency: str = "USD"
    participant_id: str
    purpose: Literal["booking_consent", "payment_authorization"] = "booking_consent"


class ConsentApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    challenge_id: str
    participant_id: str
    signature_b64: str


class ConsentRevokeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    participant_id: str


def create_gateway_app(passkey_service: PasskeyConsentService) -> FastAPI:
    app = FastAPI(title="Bookit API Gateway", version="1.0.0")
    app.add_middleware(SecurityHeadersAndTraceMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://app.bookit.local"],
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-Trace-ID"],
    )
    limiter = SlidingWindowRateLimiter(max_requests=100, window_s=60.0)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "gateway"}

    @app.post("/auth/passkey/register/options")
    def passkey_reg_options(user_id: str, request: Request) -> dict[str, str]:
        limiter.check(request.client.host if request.client else "local")
        return passkey_service.register_options(user_id)

    @app.post("/auth/passkey/register/verify")
    def passkey_reg_verify(body: PasskeyRegisterVerifyReq) -> dict:
        cred = passkey_service.register_verify(
            body.user_id, body.challenge, base64.b64decode(body.public_key_b64)
        )
        return cred.model_dump()

    @app.post("/auth/passkey/login/options")
    def passkey_login_options(user_id: str) -> dict[str, str]:
        return passkey_service.login_options(user_id)

    @app.post("/auth/passkey/login/verify")
    def passkey_login_verify(body: PasskeyLoginVerifyReq) -> dict[str, bool]:
        ok = passkey_service.login_verify(body.user_id, body.challenge, body.signature_b64)
        return {"authenticated": ok}

    @app.post("/trips/{trip_id}/consent/request")
    def consent_request(trip_id: str, body: ConsentRequestBody) -> dict:
        ch = passkey_service.request_transaction_approval(
            trip_id=trip_id,
            itinerary_snapshot_hash=body.itinerary_snapshot_hash,
            vendor_offer_id=body.vendor_offer_id,
            price_amount=body.price_amount,
            currency=body.currency,
            participant_id=body.participant_id,
            purpose=body.purpose,
        )
        return ch.model_dump()

    @app.post("/trips/{trip_id}/consent/approve")
    def consent_approve(trip_id: str, body: ConsentApproveBody) -> dict:
        try:
            rec = passkey_service.approve_transaction(
                challenge_id=body.challenge_id,
                participant_id=body.participant_id,
                signature_b64=body.signature_b64,
            )
            return rec.model_dump()
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/trips/{trip_id}/consent/revoke")
    def consent_revoke(trip_id: str, body: ConsentRevokeBody) -> dict[str, str]:
        passkey_service.revoke_consent(trip_id, body.participant_id)
        return {"status": "revoked", "trip_id": trip_id, "participant_id": body.participant_id}

    @app.get("/trips/{trip_id}/consent/status")
    def consent_status(
        trip_id: str,
        itinerary_snapshot_hash: str,
        vendor_offer_id: str,
        price_amount: float,
        currency: str = "USD",
        payer_id: str = "u1",
    ) -> dict[str, bool]:
        ready = passkey_service.verify_group_ready_to_pay(
            trip_id=trip_id,
            itinerary_snapshot_hash=itinerary_snapshot_hash,
            vendor_offer_id=vendor_offer_id,
            price_amount=price_amount,
            currency=currency,
            participants=["u1", "u2", "u3", "u4"],
            payer_id=payer_id,
        )
        return {"ready_to_pay": ready}

    return app
