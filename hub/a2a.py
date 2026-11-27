"""A2A v1.0 Agent Card Signing & Verification (Ed25519 JWS + Canonical JSON + Replay Protection)."""
from __future__ import annotations

import base64
import json
import time
import uuid
from typing import Any, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519
from pydantic import BaseModel, ConfigDict


def canonicalize_json(obj: Any) -> bytes:
    """Deterministic canonical JSON serialization (RFC 8785 subset for UTF-8 objects)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class A2ASkill(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    description: str
    tags: list[str]


class A2AAgentCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocolVersion: str = "1.0.1"
    name: str
    description: str
    url: str
    capabilities: dict[str, bool]
    securitySchemes: dict[str, Any]
    skills: list[A2ASkill]


class SignedA2AEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    msg_id: str
    sender_id: str
    recipient_id: str
    msg_type: Literal["PREFERENCE_QUERY", "PREFERENCE_PROPOSAL", "SCORE_REQUEST", "BLINDED_SCORE", "RELAX_MENU", "RELAX_RESP"]
    nonce: str
    issued_at: float
    payload: dict[str, Any]
    signature_b64: str


def sign_agent_card(card: A2AAgentCard, private_key: ed25519.Ed25519PrivateKey) -> dict[str, Any]:
    card_dict = card.model_dump()
    protected_b64 = _b64url_encode(canonicalize_json({"alg": "EdDSA", "typ": "a2a-agent-card+json"}))
    payload_b64 = _b64url_encode(canonicalize_json(card_dict))
    signing_input = f"{protected_b64}.{payload_b64}".encode("ascii")
    sig_b64 = _b64url_encode(private_key.sign(signing_input))
    return {"card": card_dict, "jws": f"{protected_b64}.{payload_b64}.{sig_b64}"}


def verify_agent_card(
    signed_bundle: dict[str, Any],
    pinned_public_key: ed25519.Ed25519PublicKey,
) -> A2AAgentCard:
    jws_str = signed_bundle.get("jws", "")
    parts = jws_str.split(".")
    if len(parts) != 3:
        raise PermissionError("A2A SECURITY REJECT: Missing or malformed JWS card signature.")
    protected_b64, payload_b64, sig_b64 = parts
    signing_input = f"{protected_b64}.{payload_b64}".encode("ascii")
    try:
        pinned_public_key.verify(_b64url_decode(sig_b64), signing_input)
    except InvalidSignature as exc:
        raise PermissionError("A2A SECURITY REJECT: Invalid Ed25519 JWS signature.") from exc

    if canonicalize_json(signed_bundle.get("card")) != _b64url_decode(payload_b64):
        raise PermissionError("A2A SECURITY REJECT: Card body does not match signed JWS payload.")
    return A2AAgentCard.model_validate(signed_bundle["card"])


def create_signed_envelope(
    trip_id: str,
    sender_id: str,
    recipient_id: str,
    msg_type: str,
    payload: dict[str, Any],
    private_key: ed25519.Ed25519PrivateKey,
) -> SignedA2AEnvelope:
    nonce = uuid.uuid4().hex
    msg_id = uuid.uuid4().hex[:12]
    issued_at = time.time()
    body = {
        "trip_id": trip_id,
        "msg_id": msg_id,
        "sender_id": sender_id,
        "recipient_id": recipient_id,
        "msg_type": msg_type,
        "nonce": nonce,
        "issued_at": issued_at,
        "payload": payload,
    }
    sig_b64 = _b64url_encode(private_key.sign(canonicalize_json(body)))
    return SignedA2AEnvelope(**body, signature_b64=sig_b64)


def verify_signed_envelope(
    env: SignedA2AEnvelope,
    pinned_public_key: ed25519.Ed25519PublicKey,
    seen_nonces: set[str],
    max_skew_seconds: int = 60,
) -> dict[str, Any]:
    if abs(time.time() - env.issued_at) > max_skew_seconds:
        raise PermissionError("A2A REPLAY REJECT: Envelope timestamp outside freshness window.")
    if env.nonce in seen_nonces:
        raise PermissionError("A2A REPLAY REJECT: Duplicate nonce detected.")
    body = env.model_dump(exclude={"signature_b64"})
    try:
        pinned_public_key.verify(_b64url_decode(env.signature_b64), canonicalize_json(body))
    except InvalidSignature as exc:
        raise PermissionError("A2A SECURITY REJECT: Invalid envelope signature.") from exc
    seen_nonces.add(env.nonce)
    return env.payload
