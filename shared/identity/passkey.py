"""WebAuthn / Passkey Registration, Login & Transaction-Bound Booking Consent."""
from __future__ import annotations

import base64
import hashlib
import json
import time
import uuid
from typing import Literal, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519
from pydantic import BaseModel, ConfigDict, Field


def _canonical_tx_hash(
    trip_id: str,
    itinerary_snapshot_hash: str,
    vendor_offer_id: str,
    price_amount: float,
    currency: str,
    participant_id: str,
    purpose: str,
    policy_version: str,
) -> str:
    payload = {
        "trip_id": trip_id,
        "itinerary_snapshot_hash": itinerary_snapshot_hash,
        "vendor_offer_id": vendor_offer_id,
        "price_amount": round(price_amount, 2),
        "currency": currency,
        "participant_id": participant_id,
        "purpose": purpose,
        "policy_version": policy_version,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class PasskeyCredential(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credential_id: str
    user_id: str
    public_key_b64: str
    sign_count: int = 0


class TransactionApprovalChallenge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_id: str
    trip_id: str
    itinerary_snapshot_hash: str
    vendor_offer_id: str
    price_amount: float
    currency: str = "USD"
    participant_id: str
    purpose: Literal["booking_consent", "payment_authorization"] = "booking_consent"
    policy_version: str = "v1"
    expires_at: float
    transaction_hash: str


class TransactionApprovalRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_id: str
    trip_id: str
    participant_id: str
    transaction_hash: str
    purpose: Literal["booking_consent", "payment_authorization"]
    status: Literal["APPROVED", "REVOKED", "INVALIDATED"] = "APPROVED"
    approved_at: float = Field(default_factory=time.time)


class PasskeyConsentService:
    """Manages WebAuthn-style passkey credentials and transaction-bound approvals."""

    def __init__(self) -> None:
        self._reg_challenges: dict[str, str] = {}
        self._login_challenges: dict[str, str] = {}
        self._credentials: dict[str, PasskeyCredential] = {}
        self._tx_challenges: dict[str, TransactionApprovalChallenge] = {}
        self._approvals: dict[tuple[str, str, str], TransactionApprovalRecord] = {}

    def register_options(self, user_id: str) -> dict[str, str]:
        ch = uuid.uuid4().hex
        self._reg_challenges[user_id] = ch
        return {"user_id": user_id, "challenge": ch, "rp_id": "bookit.local"}

    def register_verify(
        self,
        user_id: str,
        challenge: str,
        public_key_bytes: bytes,
    ) -> PasskeyCredential:
        if self._reg_challenges.get(user_id) != challenge:
            raise PermissionError("WEBAUTHN REJECT: Registration challenge mismatch.")
        cred = PasskeyCredential(
            credential_id=f"cred_{user_id}_{uuid.uuid4().hex[:8]}",
            user_id=user_id,
            public_key_b64=base64.b64encode(public_key_bytes).decode("ascii"),
        )
        self._credentials[user_id] = cred
        self._reg_challenges.pop(user_id, None)
        return cred

    def login_options(self, user_id: str) -> dict[str, str]:
        if user_id not in self._credentials:
            raise PermissionError("WEBAUTHN REJECT: No passkey registered for user.")
        ch = uuid.uuid4().hex
        self._login_challenges[user_id] = ch
        return {"user_id": user_id, "challenge": ch}

    def login_verify(self, user_id: str, challenge: str, signature_b64: str) -> bool:
        if self._login_challenges.get(user_id) != challenge:
            raise PermissionError("WEBAUTHN REJECT: Login challenge mismatch.")
        cred = self._credentials[user_id]
        pub = ed25519.Ed25519PublicKey.from_public_bytes(base64.b64decode(cred.public_key_b64))
        try:
            pub.verify(base64.b64decode(signature_b64), challenge.encode("utf-8"))
        except InvalidSignature as exc:
            raise PermissionError("WEBAUTHN REJECT: Invalid passkey login signature.") from exc
        self._login_challenges.pop(user_id, None)
        return True

    def request_transaction_approval(
        self,
        trip_id: str,
        itinerary_snapshot_hash: str,
        vendor_offer_id: str,
        price_amount: float,
        currency: str,
        participant_id: str,
        purpose: Literal["booking_consent", "payment_authorization"] = "booking_consent",
        ttl_s: int = 300,
        policy_version: str = "v1",
    ) -> TransactionApprovalChallenge:
        tx_hash = _canonical_tx_hash(
            trip_id, itinerary_snapshot_hash, vendor_offer_id, price_amount, currency,
            participant_id, purpose, policy_version,
        )
        ch = TransactionApprovalChallenge(
            challenge_id=f"txch_{uuid.uuid4().hex[:12]}",
            trip_id=trip_id,
            itinerary_snapshot_hash=itinerary_snapshot_hash,
            vendor_offer_id=vendor_offer_id,
            price_amount=price_amount,
            currency=currency,
            participant_id=participant_id,
            purpose=purpose,
            policy_version=policy_version,
            expires_at=time.time() + ttl_s,
            transaction_hash=tx_hash,
        )
        self._tx_challenges[ch.challenge_id] = ch
        return ch

    def approve_transaction(
        self,
        challenge_id: str,
        participant_id: str,
        signature_b64: str,
    ) -> TransactionApprovalRecord:
        ch = self._tx_challenges.get(challenge_id)
        if ch is None:
            raise PermissionError("CONSENT REJECT: Unknown approval challenge.")
        if ch.participant_id != participant_id:
            raise PermissionError("CONSENT REJECT: Participant mismatch.")
        if time.time() > ch.expires_at:
            raise PermissionError("CONSENT REJECT: Approval challenge expired.")

        cred = self._credentials.get(participant_id)
        if cred is None:
            raise PermissionError("CONSENT REJECT: User has no registered passkey.")
        pub = ed25519.Ed25519PublicKey.from_public_bytes(base64.b64decode(cred.public_key_b64))
        try:
            pub.verify(base64.b64decode(signature_b64), ch.transaction_hash.encode("utf-8"))
        except InvalidSignature as exc:
            raise PermissionError("CONSENT REJECT: Forged or mismatched transaction passkey signature.") from exc

        rec = TransactionApprovalRecord(
            challenge_id=ch.challenge_id,
            trip_id=ch.trip_id,
            participant_id=participant_id,
            transaction_hash=ch.transaction_hash,
            purpose=ch.purpose,
            status="APPROVED",
        )
        self._approvals[(ch.trip_id, participant_id, ch.purpose)] = rec
        return rec

    def revoke_consent(self, trip_id: str, participant_id: str) -> None:
        for purpose in ("booking_consent", "payment_authorization"):
            rec = self._approvals.get((trip_id, participant_id, purpose))
            if rec is not None:
                self._approvals[(trip_id, participant_id, purpose)] = rec.model_copy(
                    update={"status": "REVOKED"}
                )

    def verify_group_ready_to_pay(
        self,
        trip_id: str,
        itinerary_snapshot_hash: str,
        vendor_offer_id: str,
        price_amount: float,
        currency: str,
        participants: list[str],
        payer_id: str,
        policy_version: str = "v1",
    ) -> bool:
        """Require 4-of-4 valid transaction-bound consents AND separate payer authorization."""
        for pid in participants:
            rec = self._approvals.get((trip_id, pid, "booking_consent"))
            if rec is None or rec.status != "APPROVED":
                return False
            expected_hash = _canonical_tx_hash(
                trip_id, itinerary_snapshot_hash, vendor_offer_id, price_amount, currency,
                pid, "booking_consent", policy_version,
            )
            if rec.transaction_hash != expected_hash:
                # Material details changed -> approval invalidated!
                self._approvals[(trip_id, pid, "booking_consent")] = rec.model_copy(
                    update={"status": "INVALIDATED"}
                )
                return False

        payer_rec = self._approvals.get((trip_id, payer_id, "payment_authorization"))
        if payer_rec is None or payer_rec.status != "APPROVED":
            return False
        expected_payer_hash = _canonical_tx_hash(
            trip_id, itinerary_snapshot_hash, vendor_offer_id, price_amount, currency,
            payer_id, "payment_authorization", policy_version,
        )
        return payer_rec.transaction_hash == expected_payer_hash
