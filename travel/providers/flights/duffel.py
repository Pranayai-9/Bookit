"""Duffel Flights API v2 Adapter (Sandbox/Live HTTP via httpx + Capability Checks)."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from travel.providers.base import AmbiguousPaymentError, BaseFlightProvider, NotSupportedError, ProviderError
from travel.schemas.models import FlightOffer, FlightSegment, PaymentRequirements


class DuffelFlightProvider(BaseFlightProvider):
    """Duffel Flights v2 adapter; never executes live charges without explicit token & capability checks."""

    provider_name = "duffel_flights"
    supports_holds = True
    supports_cancel = True

    def __init__(
        self,
        api_token: Optional[str] = None,
        base_url: str = "https://api.duffel.com",
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self._token = api_token if api_token is not None else os.environ.get("DUFFEL_ACCESS_TOKEN", "")
        self.base_url = base_url
        self._transport = transport

    def _client(self, idempotency_key: Optional[str] = None) -> httpx.Client:
        if not self._token:
            raise ProviderError("DUFFEL_ACCESS_TOKEN is not configured.")
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Duffel-Version": "v2",
            "Content-Type": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return httpx.Client(base_url=self.base_url, headers=headers, timeout=20.0, transport=self._transport)

    @staticmethod
    def _normalize_offer(raw: dict[str, Any]) -> FlightOffer:
        slices = raw.get("slices", [])
        first_seg = slices[0]["segments"][0] if slices and slices[0].get("segments") else {}
        dep = datetime.fromisoformat(
            first_seg.get("departing_at", "2026-12-12T10:00:00+05:30").replace("Z", "+00:00")
        )
        arr = datetime.fromisoformat(
            first_seg.get("arriving_at", "2026-12-12T12:00:00+05:30").replace("Z", "+00:00")
        )
        pay_req = raw.get("payment_requirements", {})
        return FlightOffer(
            offer_id=raw["id"],
            provider="duffel_flights",
            segments=[
                FlightSegment(
                    origin=first_seg.get("origin", {}).get("iata_code", "BLR"),
                    destination=first_seg.get("destination", {}).get("iata_code", "GOI"),
                    departure_time=dep,
                    arrival_time=arr,
                    airline=raw.get("owner", {}).get("name", "Airline"),
                    flight_number=first_seg.get("marketing_carrier_flight_number", "000"),
                )
            ],
            departure_time=dep,
            arrival_time=arr,
            total_duration_min=max(30, int((arr - dep).total_seconds() // 60)),
            layovers=max(0, len(slices[0].get("segments", [])) - 1) if slices else 0,
            airline=raw.get("owner", {}).get("name", "Airline"),
            total_price=float(raw["total_amount"]),
            currency=raw.get("total_currency", "INR"),
            payment_requirements=PaymentRequirements(
                requires_instant_payment=bool(pay_req.get("requires_instant_payment", True)),
            ),
            source_reference=raw["id"],
        )

    def search_flights(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        return_date: Optional[str],
        passengers: int,
        cabin_class: str = "economy",
        currency: str = "INR",
    ) -> list[FlightOffer]:
        slices = [{"origin": origin, "destination": destination, "departure_date": departure_date}]
        if return_date:
            slices.append({"origin": destination, "destination": origin, "departure_date": return_date})
        body = {
            "data": {
                "slices": slices,
                "passengers": [{"type": "adult"} for _ in range(passengers)],
                "cabin_class": cabin_class,
            }
        }
        with self._client() as client:
            resp = client.post("/air/offer_requests", json=body)
            if resp.status_code == 429:
                raise ProviderError("Duffel rate limit exceeded.")
            resp.raise_for_status()
            offers = resp.json().get("data", {}).get("offers", [])
        return [self._normalize_offer(o) for o in offers]

    def get_offer(self, offer_id: str) -> FlightOffer:
        with self._client() as client:
            resp = client.get(f"/air/offers/{offer_id}")
            resp.raise_for_status()
            return self._normalize_offer(resp.json()["data"])

    def get_offer_conditions(self, offer_id: str) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"/air/offers/{offer_id}")
            resp.raise_for_status()
            return resp.json()["data"].get("conditions", {})

    def create_hold(self, offer_id: str, passengers: list[dict[str, Any]], idempotency_key: str) -> dict[str, Any]:
        offer = self.get_offer(offer_id)
        if offer.payment_requirements.requires_instant_payment:
            raise NotSupportedError("NOT_SUPPORTED: Selected airline offer requires instant payment; hold unsupported.")
        with self._client(idempotency_key=idempotency_key) as client:
            resp = client.post(
                "/air/orders",
                json={"data": {"type": "hold", "selected_offers": [offer_id], "passengers": passengers}},
            )
            resp.raise_for_status()
            return resp.json()["data"]

    def create_instant_order(
        self, offer_id: str, passengers: list[dict[str, Any]], payment_token: str, idempotency_key: str
    ) -> dict[str, Any]:
        offer = self.get_offer(offer_id)
        with self._client(idempotency_key=idempotency_key) as client:
            resp = client.post(
                "/air/orders",
                json={
                    "data": {
                        "type": "instant",
                        "selected_offers": [offer_id],
                        "passengers": passengers,
                        "payments": [{"type": "balance", "currency": offer.currency, "amount": str(offer.total_price)}],
                    }
                },
            )
            if resp.status_code >= 500:
                raise AmbiguousPaymentError(f"Ambiguous HTTP {resp.status_code} during instant order.")
            resp.raise_for_status()
            return resp.json()["data"]

    def get_order(self, order_id: str) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"/air/orders/{order_id}")
            resp.raise_for_status()
            return resp.json()["data"]

    def create_payment(self, order_id: str, amount: float, currency: str, idempotency_key: str) -> dict[str, Any]:
        with self._client(idempotency_key=idempotency_key) as client:
            resp = client.post(
                "/air/payments",
                json={"data": {"order_id": order_id, "payment": {"type": "balance", "currency": currency, "amount": f"{amount:.2f}"}}},
            )
            if resp.status_code >= 500:
                raise AmbiguousPaymentError(f"Ambiguous HTTP {resp.status_code} during payment.")
            resp.raise_for_status()
            return resp.json()["data"]

    def cancel_order(self, order_id: str) -> dict[str, Any]:
        with self._client() as client:
            resp = client.post("/air/order_cancellations", json={"data": {"order_id": order_id}})
            resp.raise_for_status()
            return resp.json()["data"]
