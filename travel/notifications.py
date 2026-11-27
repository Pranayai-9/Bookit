"""Async Notification Dispatcher & Organized Trip Record (Zero Sensitive PII in Logs)."""
from __future__ import annotations

import time
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class NotificationEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_type: Literal[
        "BOOKING_CONFIRMED",
        "PAYMENT_CONFIRMED",
        "BOOKING_FAILED",
        "PRICE_CHANGED",
        "SCHEDULE_CHANGED",
        "CANCELLATION_DEADLINE",
    ]
    trip_id: str
    recipient_user_id: str
    summary_message: str
    created_at: float = Field(default_factory=time.time)


class TripRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    flight_booking_ref: Optional[str] = None
    stay_confirmation_ref: Optional[str] = None
    total_amount: float
    currency: str = "INR"
    cancellation_policy: str
    participants: list[str]


class AsyncNotificationService:
    """Dispatches non-sensitive booking/change notifications without logging passenger PII."""

    def __init__(self) -> None:
        self.sent_events: list[NotificationEvent] = []

    async def notify_group(
        self,
        event_type: Literal[
            "BOOKING_CONFIRMED",
            "PAYMENT_CONFIRMED",
            "BOOKING_FAILED",
            "PRICE_CHANGED",
            "SCHEDULE_CHANGED",
            "CANCELLATION_DEADLINE",
        ],
        trip_id: str,
        user_ids: list[str],
        summary_message: str,
    ) -> list[NotificationEvent]:
        emitted: list[NotificationEvent] = []
        for uid in user_ids:
            ev = NotificationEvent(
                event_type=event_type,
                trip_id=trip_id,
                recipient_user_id=uid,
                summary_message=summary_message,
            )
            self.sent_events.append(ev)
            emitted.append(ev)
        return emitted
