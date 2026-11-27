"""Live Provider-Aware Booking Saga (Hold vs Instant Order, Revalidation, Reconciliation & Compensation)."""
from __future__ import annotations

import hashlib
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from shared.identity.passkey import PasskeyConsentService
from travel.providers.base import (
    AmbiguousPaymentError,
    BaseAccommodationProvider,
    BaseFlightProvider,
    NotSupportedError,
    ProviderError,
)
from travel.schemas.models import FlightOffer, RoomOption

LiveSagaState = Literal[
    "DRAFT",
    "SEARCHED",
    "OFFER_SELECTED",
    "PRICE_REVALIDATION",
    "CONSENT_PENDING",
    "CONSENT_COMPLETE",
    "HOLD_PENDING",
    "HELD",
    "PAYMENT_AUTHORIZATION_PENDING",
    "PAYMENT_AUTHORIZED",
    "COMMIT_PENDING",
    "RECONCILIATION_PENDING",
    "BOOKING_CONFIRMED",
    "BOOKING_FAILED",
    "COMPENSATION_PENDING",
    "COMPENSATED",
    "MANUAL_INTERVENTION_REQUIRED",
]


class LiveBookingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    state: LiveSagaState
    flight_order_id: Optional[str] = None
    stay_booking_id: Optional[str] = None
    total_charged: float = 0.0
    currency: str = "INR"
    reconciled: bool = False
    error: Optional[str] = None
    trace_events: list[str] = Field(default_factory=list)


class LiveBookingSaga:
    """Executes provider-aware multiplayer bookings with strict consent & reconciliation."""

    def __init__(
        self,
        flights: BaseFlightProvider,
        stays: BaseAccommodationProvider,
        consent_service: PasskeyConsentService,
    ) -> None:
        self.flights = flights
        self.stays = stays
        self.consent = consent_service

    @staticmethod
    def _idem_key(trip_id: str, component: str, ref_id: str) -> str:
        return hashlib.sha256(f"{trip_id}:{component}:{ref_id}".encode("utf-8")).hexdigest()

    def execute(
        self,
        trip_id: str,
        itinerary_snapshot_hash: str,
        flight_offer: FlightOffer,
        stay_rate: RoomOption,
        participants: list[str],
        payer_id: str,
        passengers: list[dict[str, Any]],
        payment_token: str = "tok_hosted_psp",
        expected_total_price: Optional[float] = None,
    ) -> LiveBookingResult:
        events: list[str] = ["OFFER_SELECTED", "PRICE_REVALIDATION"]

        # 1. Revalidate flight price + request final stay quote
        try:
            fresh_flight = self.flights.get_offer(flight_offer.offer_id)
            quoted_stay = self.stays.request_final_quote(stay_rate.rate_id)
        except ProviderError as exc:
            return LiveBookingResult(
                trip_id=trip_id, state="BOOKING_FAILED", error=str(exc), trace_events=events
            )

        actual_total = round(fresh_flight.total_price + quoted_stay.total_price, 2)
        baseline_total = expected_total_price if expected_total_price is not None else round(
            flight_offer.total_price + stay_rate.total_price, 2
        )

        # Material price change (> 0.01) invalidates prior price-bound approvals
        if abs(actual_total - baseline_total) > 0.01:
            return LiveBookingResult(
                trip_id=trip_id,
                state="CONSENT_PENDING",
                error=f"Price changed from {baseline_total} to {actual_total}; renewed 4/4 consent required.",
                trace_events=events + ["PRICE_CHANGED_APPROVALS_INVALIDATED"],
            )

        # 2. Verify 4-of-4 transaction-bound passkey consent + separate payer authorization
        ready = self.consent.verify_group_ready_to_pay(
            trip_id=trip_id,
            itinerary_snapshot_hash=itinerary_snapshot_hash,
            vendor_offer_id=flight_offer.offer_id,
            price_amount=actual_total,
            currency=fresh_flight.currency,
            participants=participants,
            payer_id=payer_id,
        )
        if not ready:
            return LiveBookingResult(
                trip_id=trip_id,
                state="CONSENT_PENDING",
                error="Require 4-of-4 transaction-bound passkey approvals + separate payer authorization.",
                trace_events=events,
            )
        events.extend(["CONSENT_COMPLETE", "PAYMENT_AUTHORIZED"])

        flight_order_id: Optional[str] = None
        stay_booking_id: Optional[str] = None
        reconciled = False

        # 3. Flight leg: Hold-first if supported, else Instant Order (after consent!)
        try:
            if not fresh_flight.payment_requirements.requires_instant_payment:
                events.append("HOLD_PENDING")
                hold = self.flights.create_hold(
                    fresh_flight.offer_id, passengers, self._idem_key(trip_id, "hold", fresh_flight.offer_id)
                )
                flight_order_id = hold["id"]
                events.append("HELD")
                events.append("COMMIT_PENDING")
                try:
                    self.flights.create_payment(
                        flight_order_id, fresh_flight.total_price, fresh_flight.currency,
                        self._idem_key(trip_id, "pay", flight_order_id),
                    )
                except AmbiguousPaymentError:
                    events.append("RECONCILIATION_PENDING")
                    ord_status = self.flights.get_order(flight_order_id)
                    if ord_status.get("status") != "CONFIRMED":
                        raise
                    reconciled = True
            else:
                events.append("COMMIT_PENDING")
                try:
                    inst = self.flights.create_instant_order(
                        fresh_flight.offer_id, passengers, payment_token,
                        self._idem_key(trip_id, "instant", fresh_flight.offer_id),
                    )
                    flight_order_id = inst["id"]
                except AmbiguousPaymentError as exc:
                    events.append("RECONCILIATION_PENDING")
                    # Reconcile without blindly retrying
                    return LiveBookingResult(
                        trip_id=trip_id,
                        state="RECONCILIATION_PENDING",
                        error=str(exc),
                        trace_events=events,
                    )
        except NotSupportedError as exc:
            return LiveBookingResult(
                trip_id=trip_id, state="BOOKING_FAILED", error=str(exc), trace_events=events
            )
        except ProviderError as exc:
            return LiveBookingResult(
                trip_id=trip_id, state="BOOKING_FAILED", error=str(exc), trace_events=events
            )

        # 4. Stay leg: Book using quoted_stay.quote_id; compensate flight if stay fails!
        try:
            bkg = self.stays.create_booking(
                quoted_stay.quote_id or quoted_stay.rate_id,
                passengers[0] if passengers else {"name": "Lead Guest"},
                self._idem_key(trip_id, "stay", quoted_stay.rate_id),
            )
            stay_booking_id = bkg["id"]
        except ProviderError as exc:
            events.append("COMPENSATION_PENDING")
            try:
                if flight_order_id:
                    self.flights.cancel_order(flight_order_id)
                events.append("COMPENSATED")
                return LiveBookingResult(
                    trip_id=trip_id,
                    state="COMPENSATED",
                    flight_order_id=flight_order_id,
                    error=f"Stay failed ({exc}); flight rolled back.",
                    trace_events=events,
                )
            except ProviderError as comp_exc:
                events.append("MANUAL_INTERVENTION_REQUIRED")
                return LiveBookingResult(
                    trip_id=trip_id,
                    state="MANUAL_INTERVENTION_REQUIRED",
                    flight_order_id=flight_order_id,
                    error=f"Stay failed ({exc}) AND compensation failed ({comp_exc}).",
                    trace_events=events,
                )

        events.append("BOOKING_CONFIRMED")
        return LiveBookingResult(
            trip_id=trip_id,
            state="BOOKING_CONFIRMED",
            flight_order_id=flight_order_id,
            stay_booking_id=stay_booking_id,
            total_charged=actual_total,
            currency=fresh_flight.currency,
            reconciled=reconciled,
            trace_events=events,
        )
