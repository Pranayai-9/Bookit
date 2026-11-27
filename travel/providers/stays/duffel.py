"""Duffel Stays Adapter (Search -> Room Rates -> Final Quote -> Booking) with Quarantine."""
from __future__ import annotations

import os
from typing import Any, Optional

import httpx

from integrations.quarantine_parser import parse_untrusted_vendor_text
from travel.providers.base import BaseAccommodationProvider, NotSupportedError, ProviderError
from travel.schemas.models import Accommodation, RoomOption


class DuffelStaysProvider(BaseAccommodationProvider):
    """Duffel Stays API adapter enforcing room-level final quotes and untrusted text quarantine."""

    provider_name = "duffel_stays"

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
            raise ProviderError("DUFFEL_ACCESS_TOKEN is not configured for Stays.")
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Duffel-Version": "v2",
            "Content-Type": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return httpx.Client(base_url=self.base_url, headers=headers, timeout=20.0, transport=self._transport)

    def search_stays(
        self,
        location: str,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        currency: str = "INR",
        step_free_only: bool = False,
    ) -> list[Accommodation]:
        with self._client() as client:
            resp = client.post(
                "/stays/search",
                json={
                    "data": {
                        "location": {"query": location},
                        "check_in_date": check_in,
                        "check_out_date": check_out,
                        "guests": [{"type": "adult"} for _ in range(adults)],
                    }
                },
            )
            resp.raise_for_status()
            results = resp.json().get("data", {}).get("results", [])

        stays: list[Accommodation] = []
        for r in results:
            acc = r.get("accommodation", {})
            # Quarantine external vendor text
            sanitized = parse_untrusted_vendor_text(
                acc.get("description", acc.get("name", "Stay")),
                source_uri=f"duffel://stays/{acc.get('id', 'unknown')}",
                extracted_price_usd=float(r.get("cheapest_rate_total_amount", 0.0)),
            )
            if step_free_only and not sanitized.step_free:
                continue
            stays.append(
                Accommodation(
                    accommodation_id=acc["id"],
                    provider="duffel_stays",
                    name=sanitized.title,
                    location=location,
                    rating=acc.get("rating"),
                    review_score=acc.get("review_score"),
                    review_count=acc.get("review_count"),
                    amenities=sanitized.tags,
                    room_options=[],
                    cancellation_terms=acc.get("cancellation_terms", "See room rate terms"),
                    total_price=float(r.get("cheapest_rate_total_amount", 0.0)),
                    currency=r.get("cheapest_rate_currency", currency),
                )
            )
        return stays

    def get_room_rates(self, accommodation_id: str) -> list[RoomOption]:
        with self._client() as client:
            resp = client.post(f"/stays/search_results/{accommodation_id}/actions/fetch_all_rates")
            resp.raise_for_status()
            rates = resp.json().get("data", {}).get("rooms", [])
        out: list[RoomOption] = []
        for rm in rates:
            for rate in rm.get("rates", []):
                out.append(
                    RoomOption(
                        rate_id=rate["id"],
                        room_name=rm.get("name", "Standard Room"),
                        step_free=bool(rm.get("step_free", False)),
                        refundable=bool(rate.get("refundable", False)),
                        cancellation_terms=rate.get("cancellation_timeline", "Non-refundable"),
                        total_price=float(rate["total_amount"]),
                        currency=rate.get("total_currency", "INR"),
                    )
                )
        return out

    def request_final_quote(self, rate_id: str) -> RoomOption:
        with self._client() as client:
            resp = client.post("/stays/quotes", json={"data": {"rate_id": rate_id}})
            resp.raise_for_status()
            q = resp.json()["data"]
        return RoomOption(
            rate_id=rate_id,
            room_name=q.get("room_name", "Quoted Room"),
            cancellation_terms=q.get("cancellation_terms", "See quote"),
            total_price=float(q["total_amount"]),
            currency=q.get("total_currency", "INR"),
            quote_id=q["id"],
        )

    def create_booking(self, quote_id: str, guest_info: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        with self._client(idempotency_key=idempotency_key) as client:
            resp = client.post(
                "/stays/bookings",
                json={"data": {"quote_id": quote_id, "guests": [guest_info]}},
            )
            resp.raise_for_status()
            return resp.json()["data"]

    def get_booking(self, booking_id: str) -> dict[str, Any]:
        with self._client() as client:
            resp = client.get(f"/stays/bookings/{booking_id}")
            resp.raise_for_status()
            return resp.json()["data"]

    def cancel_booking(self, booking_id: str) -> dict[str, Any]:
        with self._client() as client:
            resp = client.post(f"/stays/bookings/{booking_id}/actions/cancel")
            resp.raise_for_status()
            return resp.json()["data"]
