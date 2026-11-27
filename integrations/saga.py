"""Two-Phase Booking Saga: Hold -> 4-of-4 Consent -> Idempotent Commit -> Reverse Compensation."""
from __future__ import annotations

import hashlib

from contracts.models import BookingHold, BookingReceipt, CandidateItinerary, ConsentDecision
from integrations.vendors import MockVendorGateway


class BookingSaga:
    """Executes non-idempotent multi-vendor bookings safely."""

    def __init__(self, gateway: MockVendorGateway) -> None:
        self.gateway = gateway

    @staticmethod
    def _idempotency_key(trip_id: str, option_id: str, vendor: str) -> str:
        return hashlib.sha256(f"{trip_id}:{option_id}:{vendor}".encode("utf-8")).hexdigest()

    def execute(
        self,
        trip_id: str,
        plan: CandidateItinerary,
        consents: list[ConsentDecision],
        headcount: int = 4,
    ) -> BookingReceipt:
        # 1. Require 4-of-4 explicit human consent approvals
        approved_agents = {
            c.agent_id for c in consents if c.option_id == plan.plan_id and c.decision == "approve"
        }
        if len(approved_agents) < headcount:
            return BookingReceipt(
                trip_id=trip_id,
                option_id=plan.plan_id,
                status="ABORTED_NO_CONSENT",
                error=f"Require {headcount}-of-{headcount} approvals, got {len(approved_agents)}.",
            )

        # 2. HOLD each component
        flight_hold = self.gateway.create_hold(
            "flight", plan.plan_id, plan.flight_cost_pp_usd * headcount
        )
        hotel_hold = self.gateway.create_hold(
            "hotel", plan.plan_id, plan.hotel_cost_pp_usd * headcount
        )
        holds: list[BookingHold] = [flight_hold, hotel_hold]
        committed: list[BookingHold] = []
        idem_keys: list[str] = []

        # 3. COMMIT with deterministic idempotency keys
        try:
            for h in holds:
                ikey = self._idempotency_key(trip_id, plan.plan_id, h.vendor)
                idem_keys.append(ikey)
                committed.append(self.gateway.commit_hold(h.hold_id, ikey))
            return BookingReceipt(
                trip_id=trip_id,
                option_id=plan.plan_id,
                status="CONFIRMED",
                holds=committed,
                idempotency_keys=idem_keys,
            )
        except Exception as exc:
            # 4. Reverse compensation on any failure
            rolled_back: list[BookingHold] = []
            for h in reversed(holds):
                rolled_back.append(self.gateway.cancel_hold(h.hold_id))
            return BookingReceipt(
                trip_id=trip_id,
                option_id=plan.plan_id,
                status="ROLLED_BACK",
                holds=rolled_back,
                idempotency_keys=idem_keys,
                error=str(exc),
            )
