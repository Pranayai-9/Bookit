"""Deterministic Disclosure Gate: the ONLY exit for Personal Agent data."""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Optional

from contracts.models import (
    AuditRecord,
    Disclosure,
    FieldAnswer,
    PreferenceQuery,
    Sensitivity,
    compute_gate_stamp,
)
from gate.policy import DisclosurePolicy


class AuditLog:
    """Append-only, SHA-256 hash-chained audit log (stores metadata only, never raw values)."""

    def __init__(self, log_path: str) -> None:
        self.log_path = log_path
        os.makedirs(os.path.dirname(log_path), exist_ok=True)

    def _last_hash(self) -> str:
        if not os.path.exists(self.log_path):
            return "0" * 64
        with open(self.log_path, "rb") as f:
            lines = f.readlines()
        if not lines:
            return "0" * 64
        return json.loads(lines[-1].decode("utf-8")).get("entry_hash", "0" * 64)

    def append(
        self,
        agent_id: str,
        query_id: str,
        field: str,
        level_released: Disclosure,
        purpose: str,
        decision: str,
    ) -> str:
        prev_hash = self._last_hash()
        body = {
            "ts": time.time(),
            "agent_id": agent_id,
            "query_id": query_id,
            "field": field,
            "level_released": int(level_released),
            "purpose": purpose[:80],
            "decision": decision,
            "prev_hash": prev_hash,
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        entry_hash = hashlib.sha256(canonical).hexdigest()
        record = AuditRecord(**body, entry_hash=entry_hash)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(record.model_dump_json() + "\n")
        return entry_hash

    def verify_chain(self) -> bool:
        if not os.path.exists(self.log_path):
            return True
        prev = "0" * 64
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec["prev_hash"] != prev:
                    return False
                stored_hash = rec.pop("entry_hash")
                canonical = json.dumps(rec, sort_keys=True, separators=(",", ":")).encode("utf-8")
                expected = hashlib.sha256(canonical).hexdigest()
                if stored_hash != expected:
                    return False
                prev = stored_hash
        return True


def _bucket_number(val: float) -> str:
    """Snap numeric values (e.g. budgets) to >=20% coarse bands so exact figures never leak."""
    if val <= 0:
        return "0"
    bands = [
        (0, 500, "0-500"),
        (500, 1000, "500-1000"),
        (1000, 1500, "1000-1500"),
        (1500, 2000, "1500-2000"),
        (2000, 3000, "2000-3000"),
        (3000, 5000, "3000-5000"),
    ]
    for lo, hi, label in bands:
        if lo <= val < hi:
            return label
    return "5000+"


def reduce_to_level(raw: FieldAnswer, cap: Disclosure) -> FieldAnswer:
    """Pure deterministic reducer: L3 -> L2 -> L1 -> L0."""
    if cap == Disclosure.L0_NONE or raw.value is None:
        stamp = compute_gate_stamp(raw.field, Disclosure.L0_NONE, None, True)
        return FieldAnswer(
            field=raw.field,
            level=Disclosure.L0_NONE,
            value=None,
            redacted=True,
            gate_stamp=stamp,
        )

    if cap == Disclosure.L1_FEASIBILITY:
        feasible = bool(raw.value)
        stamp = compute_gate_stamp(raw.field, Disclosure.L1_FEASIBILITY, feasible, False)
        return FieldAnswer(
            field=raw.field,
            level=Disclosure.L1_FEASIBILITY,
            value=feasible,
            redacted=False,
            gate_stamp=stamp,
        )

    if cap == Disclosure.L2_BUCKET:
        val = raw.value
        if isinstance(val, bool):
            bucketed: str | float | bool | list[str] = val
        elif isinstance(val, (int, float)):
            bucketed = _bucket_number(float(val))
        elif isinstance(val, list):
            # Coarse tag list (max 4 short normalized tags, no free-text sentences)
            bucketed = [str(x).strip().lower()[:24] for x in val[:4]]
        else:
            # Coarse string label only (strip long text / numbers)
            bucketed = str(val).strip().lower()[:24]
        stamp = compute_gate_stamp(raw.field, Disclosure.L2_BUCKET, bucketed, False)
        return FieldAnswer(
            field=raw.field,
            level=Disclosure.L2_BUCKET,
            value=bucketed,
            redacted=False,
            gate_stamp=stamp,
        )

    # L3_EXACT
    stamp = compute_gate_stamp(raw.field, Disclosure.L3_EXACT, raw.value, False)
    return FieldAnswer(
        field=raw.field,
        level=Disclosure.L3_EXACT,
        value=raw.value,
        redacted=False,
        gate_stamp=stamp,
    )


def gate(
    agent_id: str,
    raw: FieldAnswer,
    policy: DisclosurePolicy,
    query: PreferenceQuery,
    sensitivity: Sensitivity,
    audit_log: Optional[AuditLog] = None,
) -> FieldAnswer:
    """Deterministic Disclosure Gate: reduces raw answer to allowed level and logs audit record."""
    policy_cap = policy.cap(raw.field, query.social_context, query.purpose, sensitivity)
    cap = Disclosure(min(int(query.max_level), int(policy_cap)))
    ans = reduce_to_level(raw, cap)
    decision = "redact" if ans.redacted else "allow"
    if audit_log is not None:
        audit_log.append(
            agent_id=agent_id,
            query_id=query.query_id,
            field=raw.field,
            level_released=cap,
            purpose=query.purpose,
            decision=decision,
        )
    return ans
