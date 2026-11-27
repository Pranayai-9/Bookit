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
