"""Privacy Receipt Generator: User-Facing Transparency Report from Hash-Chained Audit Log."""
from __future__ import annotations

import json
import os
from typing import Any

from pydantic import BaseModel, ConfigDict

from gate.gate import AuditLog


class PrivacyReceiptEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ts: float
    query_id: str
    field: str
    level_released: int
    purpose: str
    decision: str


class PrivacyReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    chain_verified: bool
    total_disclosures: int
    entries: list[PrivacyReceiptEntry]


def generate_privacy_receipt(audit_log: AuditLog, agent_id: str) -> PrivacyReceipt:
    """Build a verifiable Privacy Receipt for a single user from the hash-chained audit log."""
    verified = audit_log.verify_chain()
    entries: list[PrivacyReceiptEntry] = []

    if os.path.exists(audit_log.log_path):
        with open(audit_log.log_path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                rec: dict[str, Any] = json.loads(line)
                if rec.get("agent_id") == agent_id:
                    entries.append(
                        PrivacyReceiptEntry(
                            ts=rec["ts"],
                            query_id=rec["query_id"],
                            field=rec["field"],
                            level_released=rec["level_released"],
                            purpose=rec["purpose"],
                            decision=rec["decision"],
                        )
                    )

    return PrivacyReceipt(
        agent_id=agent_id,
        chain_verified=verified,
        total_disclosures=len(entries),
        entries=entries,
    )


class TripPrivacyActivity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trip_id: str
    agent_id: str
    event_type: str
    recipient: str
    purpose: str
    disclosure_level: int
    status: str = "ACTIVE"


class TripPrivacyLedger:
    """Tracks full per-trip privacy flows and executes revocation propagation."""

    def __init__(self) -> None:
        self.activities: list[TripPrivacyActivity] = []
        self.revoked_grants: set[tuple[str, str]] = set()
        self.cached_disclosures: dict[tuple[str, str], dict] = {}
        self.active_capabilities: dict[tuple[str, str], list[str]] = {}

    def record_activity(self, act: TripPrivacyActivity) -> None:
        if (act.trip_id, act.agent_id) in self.revoked_grants and act.event_type != "REVOKED":
            raise PermissionError(
                f"REVOKED GRANT: Future disclosure blocked for '{act.agent_id}' on '{act.trip_id}'."
            )
        self.activities.append(act)

    def revoke_participant_access(self, trip_id: str, agent_id: str) -> dict[str, Any]:
        """Propagate revocation: block future disclosures, invalidate capabilities,
        clear cached disclosures, and emit non-sensitive audit record.
        Does NOT automatically cancel already-confirmed airline/hotel tickets.
        """
        self.revoked_grants.add((trip_id, agent_id))
        invalidated_caps = self.active_capabilities.pop((trip_id, agent_id), [])
        cleared_cache = self.cached_disclosures.pop((trip_id, agent_id), None) is not None
        self.activities.append(
            TripPrivacyActivity(
                trip_id=trip_id,
                agent_id=agent_id,
                event_type="REVOKED",
                recipient="orchestrator",
                purpose="user_revocation",
                disclosure_level=0,
                status="REVOKED",
            )
        )
        return {
            "trip_id": trip_id,
            "agent_id": agent_id,
            "future_disclosures_blocked": True,
            "invalidated_capabilities": invalidated_caps,
            "cache_cleared": cleared_cache,
            "external_tickets_untouched": True,
        }
