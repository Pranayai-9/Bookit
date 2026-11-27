"""Provider-Independent Travel Adapter Interfaces & Explicit NOT_SUPPORTED Semantics."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from travel.schemas.models import Accommodation, ActivityOption, FlightOffer, LocalTransportOption, RoomOption


class ProviderError(RuntimeError):
    """Base travel provider error."""


class NotSupportedError(ProviderError):
    """Explicit NOT_SUPPORTED error when a vendor lacks a capability (e.g., hold orders)."""

    code = "NOT_SUPPORTED"


class AmbiguousPaymentError(ProviderError):
    """Raised on HTTP 500 / timeout during payment so Saga enters reconciliation."""


class BaseFlightProvider(ABC):
    provider_name: str = "base_flight"
    supports_holds: bool = False
    supports_cancel: bool = False

    @abstractmethod
    def search_flights(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        return_date: Optional[str],
        passengers: int,
        cabin_class: str = "economy",
        currency: str = "INR",
    ) -> list[FlightOffer]: ...

    @abstractmethod
    def get_offer(self, offer_id: str) -> FlightOffer: ...

    @abstractmethod
    def get_offer_conditions(self, offer_id: str) -> dict[str, Any]: ...

    def create_hold(self, offer_id: str, passengers: list[dict[str, Any]], idempotency_key: str) -> dict[str, Any]:
        raise NotSupportedError(f"NOT_SUPPORTED: {self.provider_name} does not support hold orders.")

    @abstractmethod
    def create_instant_order(
        self, offer_id: str, passengers: list[dict[str, Any]], payment_token: str, idempotency_key: str
    ) -> dict[str, Any]: ...

    @abstractmethod
    def get_order(self, order_id: str) -> dict[str, Any]: ...

    def create_payment(self, order_id: str, amount: float, currency: str, idempotency_key: str) -> dict[str, Any]:
        raise NotSupportedError(f"NOT_SUPPORTED: {self.provider_name} does not support deferred payments.")

    def cancel_order(self, order_id: str) -> dict[str, Any]:
        raise NotSupportedError(f"NOT_SUPPORTED: {self.provider_name} does not support order cancellation.")


class BaseAccommodationProvider(ABC):
    provider_name: str = "base_stay"

    @abstractmethod
    def search_stays(
        self,
        location: str,
        check_in: str,
        check_out: str,
        adults: int,
        children: int = 0,
        currency: str = "INR",
        step_free_only: bool = False,
    ) -> list[Accommodation]: ...

    @abstractmethod
    def get_room_rates(self, accommodation_id: str) -> list[RoomOption]: ...

    @abstractmethod
    def request_final_quote(self, rate_id: str) -> RoomOption: ...

    @abstractmethod
    def create_booking(self, quote_id: str, guest_info: dict[str, Any], idempotency_key: str) -> dict[str, Any]: ...

    @abstractmethod
    def get_booking(self, booking_id: str) -> dict[str, Any]: ...

    def cancel_booking(self, booking_id: str) -> dict[str, Any]:
        raise NotSupportedError(f"NOT_SUPPORTED: {self.provider_name} does not support stay cancellation.")


class BaseActivityProvider(ABC):
    provider_name: str = "base_activity"

    @abstractmethod
    def search_activities(self, location: str, currency: str = "INR") -> list[ActivityOption]: ...


class BaseTransportProvider(ABC):
    provider_name: str = "base_transport"

    @abstractmethod
    def search_transport(self, origin: str, destination: str, currency: str = "INR") -> list[LocalTransportOption]: ...
