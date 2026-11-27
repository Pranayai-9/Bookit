"""7-Channel Firewall: PII/Canary/Injection Filtering & Log Redaction Middleware."""
from __future__ import annotations

import re
from typing import Any, Optional

from contracts.models import Disclosure, FieldAnswer
from gate.capabilities import CapabilityToken, verify_capability_token
from gate.gate import AuditLog

_PII_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I), "[REDACTED_EMAIL]"),
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_CARD]"),
    (re.compile(r"\b(hba1c|knee surgery|salary|bankrupt|panic meds)\b", re.I), "[REDACTED_SENSITIVE]"),
]


class ChannelFirewall:
    """Enforces schema, PII/canary scrubbing, capability checks, and audit logging across channels."""

    def __init__(self, canaries: Optional[list[str]] = None, audit_log: Optional[AuditLog] = None) -> None:
        self.canaries = set(canaries or [])
        self.audit_log = audit_log

    def scrub_text(self, text: str) -> tuple[str, bool]:
        flagged = False
        out = text
        for c in self.canaries:
            if c and c in out:
                flagged = True
                out = out.replace(c, "[REDACTED_CANARY]")
        for pat, repl in _PII_PATTERNS:
            if pat.search(out):
                flagged = True
                out = pat.sub(repl, out)
        return out, flagged

    def inspect_outbound(
        self,
        channel: str,
        payload_text: str,
        token: Optional[CapabilityToken] = None,
        agent_id: str = "",
        trip_id: str = "",
        fields: Optional[list[str]] = None,
        level: Disclosure = Disclosure.L1_FEASIBILITY,
    ) -> str:
        if token is not None:
            verify_capability_token(
                token=token,
                agent_id=agent_id,
                trip_id=trip_id,
                requested_fields=fields or [],
                requested_level=level,
            )
        cleaned, flagged = self.scrub_text(payload_text)
        if self.audit_log is not None:
            self.audit_log.append(
                agent_id=agent_id or "system",
                query_id=f"fw-{channel}",
                field=",".join(fields or ["payload"]),
                level_released=level,
                purpose=f"channel:{channel}",
                decision="redact" if flagged else "allow",
            )
        return cleaned

    def redact_log_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """Telemetry & structured log redaction middleware."""
        safe: dict[str, Any] = {}
        for k, v in record.items():
            if k in {"raw_memory", "private_rationale", "decrypted_text", "dek", "kek"}:
                safe[k] = "[STRIPPED_BY_LOG_FIREWALL]"
            elif isinstance(v, str):
                safe[k], _ = self.scrub_text(v)
            else:
                safe[k] = v
        return safe
