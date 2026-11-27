"""Deduplicated Multi-Provider Travel Search Service with Non-Sensitive Offer Caching."""
from __future__ import annotations

import time
from typing import Any

from travel.providers.base import (
    BaseAccommodationProvider,
    BaseActivityProvider,
    BaseFlightProvider,
    BaseTransportProvider,
)
from travel.schemas.models import normalize_airport_code


class TravelSearchService:
    """Searches flights, stays, activities, and local transport with deduplicated short-lived caching.
    Cache keys include ONLY public inventory dimensions (never private participant memory).
    """

    def __init__(
        self,
        flights: BaseFlightProvider,
        stays: BaseAccommodationProvider,
        activities: BaseActivityProvider,
        transport: BaseTransportProvider,
        cache_ttl_s: float = 120.0,
    ) -> None:
        self.flights = flights
        self.stays = stays
        self.activities = activities
        self.transport = transport
        self.cache_ttl_s = cache_ttl_s
        self._cache: dict[tuple, tuple[float, Any]] = {}
        self.vendor_calls: int = 0
        self.cache_hits: int = 0

    def search_bundle(
        self,
        origin_city: str,
        destination_city: str,
        departure_date: str,
        return_date: str,
        headcount: int,
        currency: str = "INR",
        step_free_only: bool = False,
    ) -> dict[str, Any]:
        orig = normalize_airport_code(origin_city)
        dest = normalize_airport_code(destination_city)
        key = (orig, dest, departure_date, return_date, headcount, currency, step_free_only)
        now = time.time()

        if key in self._cache:
            ts, val = self._cache[key]
            if now - ts < self.cache_ttl_s:
                self.cache_hits += 1
                return val

        self.vendor_calls += 4
        flight_offers = self.flights.search_flights(orig, dest, departure_date, return_date, headcount, currency=currency)
        stay_offers = self.stays.search_stays(destination_city, departure_date, return_date, headcount, currency=currency, step_free_only=step_free_only)
        activity_offers = self.activities.search_activities(destination_city, currency=currency)
        transport_offers = self.transport.search_transport(dest, destination_city, currency=currency)

        bundle = {
            "flights": flight_offers,
            "stays": stay_offers,
            "activities": activity_offers,
            "transport": transport_offers,
        }
        self._cache[key] = (now, bundle)
        return bundle
