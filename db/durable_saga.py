"""Durable PostgreSQL/SQLAlchemy Booking Workflow with Transactional Outbox."""
from __future__ import annotations

import json
import time
import uuid
from typing import Literal

from db.models import BookingEventOutboxRow, BookingSagaRow
from db.session import DatabaseSessionManager

SagaState = Literal[
    "CREATED",
    "VALIDATING",
    "DISCLOSURE_PENDING",
    "DISCLOSURE_COMPLETE",
    "PROPOSAL_AGGREGATION",
    "ITINERARY_READY",
    "CONSENT_PENDING",
    "BOOKING_PENDING",
    "BOOKING_COMPLETE",
    "COMPENSATING",
    "FAILED",
    "MANUAL_INTERVENTION_REQUIRED",
]

_ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "CREATED": {"VALIDATING", "FAILED"},
    "VALIDATING": {"DISCLOSURE_PENDING", "FAILED"},
    "DISCLOSURE_PENDING": {"DISCLOSURE_COMPLETE", "FAILED"},
    "DISCLOSURE_COMPLETE": {"PROPOSAL_AGGREGATION", "FAILED"},
    "PROPOSAL_AGGREGATION": {"ITINERARY_READY", "FAILED"},
    "ITINERARY_READY": {"CONSENT_PENDING", "FAILED"},
    "CONSENT_PENDING": {"BOOKING_PENDING", "FAILED"},
    "BOOKING_PENDING": {"BOOKING_COMPLETE", "COMPENSATING", "MANUAL_INTERVENTION_REQUIRED"},
    "COMPENSATING": {"FAILED", "MANUAL_INTERVENTION_REQUIRED"},
    "BOOKING_COMPLETE": set(),
    "FAILED": set(),
    "MANUAL_INTERVENTION_REQUIRED": set(),
}


class DurableBookingWorkflow:
    """Persists every saga state transition + outbox event atomically before publishing."""

    def __init__(self, db: DatabaseSessionManager) -> None:
        self.db = db

    def create_saga(self, saga_id: str, trip_id: str, option_id: str) -> BookingSagaRow:
        with self.db.service_session() as s:
            row = BookingSagaRow(
                saga_id=saga_id,
                trip_id=trip_id,
                option_id=option_id,
                state="CREATED",
                payload_json="{}",
                updated_at=time.time(),
            )
            s.merge(row)
            s.add(
                BookingEventOutboxRow(
                    event_id=f"evt_{uuid.uuid4().hex[:12]}",
                    saga_id=saga_id,
                    event_type="SAGA_CREATED",
                    payload_json=json.dumps({"trip_id": trip_id, "option_id": option_id}),
                    published=False,
                )
            )
            return row

    def transition(self, saga_id: str, next_state: SagaState, event_payload: dict | None = None) -> BookingSagaRow:
        with self.db.service_session() as s:
            row = s.get(BookingSagaRow, saga_id)
            if row is None:
                raise KeyError(f"Saga '{saga_id}' not found.")
            allowed = _ALLOWED_TRANSITIONS.get(row.state, set())
            if next_state not in allowed:
                raise ValueError(f"Invalid saga transition: {row.state} -> {next_state}")
            row.state = next_state
            row.updated_at = time.time()
            if event_payload is not None:
                row.payload_json = json.dumps(event_payload)
            s.add(
                BookingEventOutboxRow(
                    event_id=f"evt_{uuid.uuid4().hex[:12]}",
                    saga_id=saga_id,
                    event_type=f"STATE_{next_state}",
                    payload_json=json.dumps(event_payload or {}),
                    published=False,
                )
            )
            return row

    def get_saga(self, saga_id: str) -> BookingSagaRow | None:
        with self.db.service_session() as s:
            return s.get(BookingSagaRow, saga_id)

    def fetch_unpublished_outbox(self) -> list[BookingEventOutboxRow]:
        with self.db.service_session() as s:
            return (
                s.query(BookingEventOutboxRow)
                .filter(BookingEventOutboxRow.published == False)  # noqa: E712
                .all()
            )

    def mark_outbox_published(self, event_id: str) -> None:
        with self.db.service_session() as s:
            evt = s.get(BookingEventOutboxRow, event_id)
            if evt is not None:
                evt.published = True
