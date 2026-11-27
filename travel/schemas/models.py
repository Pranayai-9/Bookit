"""Normalized Travel Provider Schemas (Flights, Stays, Activities, Local Transport) & India Localization."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

IST = timezone(timedelta(hours=5, minutes=30), name="IST")

_CITY_TO_IATA: dict[str, str] = {
    "bengaluru": "BLR",
    "bangalore": "BLR",
    "blr": "BLR",
    "goa": "GOI",
    "goi": "GOI",
    "delhi": "DEL",
    "new delhi": "DEL",
    "del": "DEL",
    "mumbai": "BOM",
    "bombay": "BOM",
    "bom": "BOM",
    "hyderabad": "HYD",
    "hyd": "HYD",
    "kyoto": "KIX",
    "osaka": "KIX",
    "kix": "KIX",
    "tokyo": "HND",
    "hnd": "HND",
}


def normalize_airport_code(city_or_code: str) -> str:
    key = city_or_code.strip().lower()
    return _CITY_TO_IATA.get(key, city_or_code.strip().upper()[:3])


def validate_phone_number(phone: str) -> bool:
    """Validate Indian (+91XXXXXXXXXX or 10-digit mobile) and international E.164 numbers."""
    cleaned = re.sub(r"[\s\-()]", "", phone)
    return bool(re.match(r"^(\+91[6-9]\d{9}|[6-9]\d{9}|\+[1-9]\d{7,14})$", cleaned))


def format_currency(amount: float, currency: str = "INR") -> str:
    if currency.upper() == "INR":
        return f"₹{amount:,.2f}"
    if currency.upper() == "USD":
        return f"${amount:,.2f}"
    return f"{currency.upper()} {amount:,.2f}"


class PaymentRequirements(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requires_instant_payment: bool = True
    payment_required_by: Optional[datetime] = None
    price_guarantee_expires_at: Optional[datetime] = None


class FlightSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: str
    destination: str
    departure_time: datetime
    arrival_time: datetime
    airline: str
    flight_number: str

    @field_validator("departure_time", "arrival_time")
    @classmethod
    def require_timezone_aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("Flight timestamps must be timezone-aware (never naive local datetime).")
        return v


class FlightOffer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offer_id: str
    provider: str
    segments: list[FlightSegment]
    departure_time: datetime
    arrival_time: datetime
    total_duration_min: int
    layovers: int
    airline: str
    cabin_class: str = "economy"
    baggage_information: str = "15kg check-in"
    total_price: float
    currency: str = "INR"
    payment_requirements: PaymentRequirements = Field(default_factory=PaymentRequirements)
    expires_at: Optional[datetime] = None
    source_reference: str


class RoomOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rate_id: str
    room_name: str
    max_adults: int = 2
    step_free: bool = False
    refundable: bool = False
    cancellation_terms: str
    total_price: float
    currency: str = "INR"
    quote_id: Optional[str] = None


class Accommodation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accommodation_id: str
    provider: str
    name: str
    location: str
    property_type: str = "hotel"
    rating: Optional[float] = None
    review_score: Optional[float] = None
    review_count: Optional[int] = None
    photos: list[str] = Field(default_factory=list)
    amenities: list[str] = Field(default_factory=list)
    room_options: list[RoomOption] = Field(default_factory=list)
    cancellation_terms: str
    total_price: float
    currency: str = "INR"


class ActivityOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: str
    provider: str
    name: str
    location: str
    open_hour: float
    close_hour: float
    duration_hours: float
    price_pp: float
    currency: str = "INR"
    step_free_access: bool = True
    tags: list[str] = Field(default_factory=list)
    restrictions: list[str] = Field(default_factory=list)


class LocalTransportOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transport_id: str
    provider: str
    mode: Literal["airport_transfer", "rental_car", "taxi_estimate", "public_transport", "intercity_ground"]
    origin: str
    destination: str
    duration_min: int
    estimated_price: float
    currency: str = "INR"
