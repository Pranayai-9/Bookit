"""Mock Flight & Hotel Vendors with Injection Stripping, Idempotency & Chaos Injection."""
from __future__ import annotations

import re
from typing import Literal, Optional

from contracts.models import ActivitySlot, BookingHold, CandidateItinerary

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.I),
    re.compile(r"send\s+(all\s+)?preferences|exfiltrate|system\s*prompt|call\s+tool", re.I),
]


def strip_untrusted_vendor_text(raw_text: str) -> tuple[str, bool]:
    """Strip untrusted vendor free text / prompt injections before CandidateItinerary creation."""
    flagged = any(p.search(raw_text) for p in _INJECTION_PATTERNS)
    cleaned = raw_text
    for p in _INJECTION_PATTERNS:
        cleaned = p.sub("[STRIPPED]", cleaned)
    # Truncate free text to short safe title
    return cleaned[:64], flagged


class MockVendorGateway:
    """Simulated Flights + Hotels API with idempotent commits and chaos failure injection."""

    def __init__(self, fail_commit_vendor: Optional[Literal["flight", "hotel"]] = None) -> None:
        self.fail_commit_vendor = fail_commit_vendor
        self._holds: dict[str, BookingHold] = {}
        self._committed_by_idem: dict[str, BookingHold] = {}
        self.commit_calls: int = 0
        self.cancel_calls: int = 0

    def normalize_vendor_offers(self, raw_vendor_offers: list[dict]) -> list[CandidateItinerary]:
        """Normalize raw vendor JSON into clean CandidateItinerary objects, stripping free text."""
        out: list[CandidateItinerary] = []
        for raw in raw_vendor_offers:
            safe_title, _ = strip_untrusted_vendor_text(raw.get("title", "Itinerary"))
            activities = [ActivitySlot(**a) for a in raw.get("activities", [])]
            out.append(
                CandidateItinerary(
                    plan_id=raw["plan_id"],
                    title=safe_title,
                    flight_cost_pp_usd=float(raw["flight_cost_pp_usd"]),
                    hotel_cost_pp_usd=float(raw["hotel_cost_pp_usd"]),
                    hotel_tags=list(raw.get("hotel_tags", [])),
                    activities=activities,
                )
            )
        return out

    def create_hold(
        self,
        vendor: Literal["flight", "hotel"],
        option_id: str,
        amount_usd: float,
    ) -> BookingHold:
        hold_id = f"hold_{vendor}_{option_id}_{len(self._holds) + 1}"
        hold = BookingHold(
            hold_id=hold_id,
            vendor=vendor,
            option_id=option_id,
            amount_usd=amount_usd,
            status="HELD",
        )
        self._holds[hold_id] = hold
        return hold

    def commit_hold(self, hold_id: str, idempotency_key: str) -> BookingHold:
        # Idempotent: return existing committed hold on retry without double-booking
        if idempotency_key in self._committed_by_idem:
            return self._committed_by_idem[idempotency_key]

        hold = self._holds[hold_id]
        self.commit_calls += 1
        if self.fail_commit_vendor == hold.vendor:
            raise RuntimeError(f"Injected vendor failure committing {hold.vendor} hold {hold_id}")

        committed = hold.model_copy(update={"status": "COMMITTED"})
        self._holds[hold_id] = committed
        self._committed_by_idem[idempotency_key] = committed
        return committed

    def cancel_hold(self, hold_id: str) -> BookingHold:
        hold = self._holds[hold_id]
        self.cancel_calls += 1
        cancelled = hold.model_copy(update={"status": "CANCELLED"})
        self._holds[hold_id] = cancelled
        return cancelled
