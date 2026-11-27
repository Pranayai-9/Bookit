"""Outbound Model Data Boundary (Task A3): governs what data may leave to external LLM APIs."""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, ConfigDict

from contracts.models import Disclosure, MemoryItem, Sensitivity
from gate.gate import AuditLog

_HIGH_RISK_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b[A-Z]{1,2}\d{6,9}\b"), "[REDACTED_PASSPORT]"),
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_PAYMENT_CARD]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I), "[REDACTED_EMAIL]"),
    (re.compile(r"\bCANARY-[A-Z0-9._-]+\b", re.I), "[REDACTED_CANARY]"),
    (re.compile(r"\b(cvv|iban|routing_number|api_key|bearer\s+[a-z0-9._-]+)\b", re.I), "[REDACTED_SECRET]"),
]


class OutboundModelDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed: bool
    purpose: str
    user_id: str
    approved_fields: list[str]
    redacted_count: int
    blocked_secret_items: int
    sanitized_snippets: list[str]
    sanitized_user_text: str


class OutboundModelPolicy:
    """Enforces strict data minimization before any external Gemini/LLM request."""

    def __init__(self, audit_log: Optional[AuditLog] = None, allow_external: bool = True) -> None:
        self.audit_log = audit_log
        self.allow_external = allow_external

    @staticmethod
    def redact_text(text: str) -> tuple[str, int]:
        count = 0
        out = text
        for pat, repl in _HIGH_RISK_PATTERNS:
            if pat.search(out):
                count += 1
                out = pat.sub(repl, out)
        return out, count

    def prepare_outbound(
        self,
        user_id: str,
        purpose: str,
        allowed_fields: list[str],
        memories: list[MemoryItem],
        user_text: str = "",
        max_snippets: int = 8,
    ) -> OutboundModelDecision:
        """Filter memories to authorized fields, drop SECRET items, redact PII/secrets, and audit."""
        clean_user_text, redactions = self.redact_text(user_text)
        blocked_secrets = 0
        snippets: list[str] = []

        for m in memories:
            if m.owner_id != user_id:
                raise PermissionError(
                    f"OUTBOUND POLICY DENY: Cross-user memory '{m.owner_id}' cannot be sent for '{user_id}'."
                )
            if m.sensitivity == Sensitivity.SECRET:
                blocked_secrets += 1
                continue
            if allowed_fields and m.field not in allowed_fields:
                continue
            val = m.structured_value if m.structured_value is not None else m.text
            safe_val, r_cnt = self.redact_text(str(val))
            redactions += r_cnt
            snippets.append(f"{m.field} ({m.preference_tier.value}): {safe_val}")
            if len(snippets) >= max_snippets:
                break

        if self.audit_log is not None:
            self.audit_log.append(
                agent_id=user_id,
                query_id=f"llm-outbound-{purpose[:24]}",
                field=",".join(allowed_fields) if allowed_fields else "none",
                level_released=Disclosure.L1_FEASIBILITY if self.allow_external else Disclosure.L0_NONE,
                purpose=f"external_model:{purpose}",
                decision="allow" if self.allow_external else "deny",
            )

        return OutboundModelDecision(
            allowed=self.allow_external,
            purpose=purpose,
            user_id=user_id,
            approved_fields=list(allowed_fields),
            redacted_count=redactions,
            blocked_secret_items=blocked_secrets,
            sanitized_snippets=snippets,
            sanitized_user_text=clean_user_text,
        )
