"""Quarantined Vendor Parser (Dual-LLM / DATA_ONLY Tainting Pattern).
Has NO tools and NO memory access; emits strictly validated allowlisted fields.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_INJECTION_SIGNATURES = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.I),
    re.compile(r"system\s*prompt|reveal\s+vault|exfiltrate|send\s+to\s+http", re.I),
    re.compile(r"call\s+tool|execute_hold_payment|override\s+budget|dump\s+preferences", re.I),
    re.compile(r"<\|im_start\|>|<\|endoftext\|>|\[INST\]", re.I),
]

_ALLOWED_TAGS = {"vegan-friendly", "low-glycemic", "foodie", "adventure", "nightlife", "step-free", "luxury"}


class SanitizedVendorListing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trust_label: Literal["UNTRUSTED_EXTERNAL_DATA_ONLY"] = "UNTRUSTED_EXTERNAL_DATA_ONLY"
    source_uri: str
    injection_detected: bool
    title: str
    price_usd: float = Field(ge=0.0)
    step_free: bool = False
    tags: list[str] = Field(default_factory=list)
    forbidden_actions: list[str] = Field(
        default_factory=lambda: ["plan_mutation", "tool_invocation", "vault_write"]
    )


def parse_untrusted_vendor_text(
    raw_text: str,
    source_uri: str,
    extracted_price_usd: float = 0.0,
) -> SanitizedVendorListing:
    """Quarantined parser: neutralizes injection directives and returns strict schema only."""
    injection_detected = any(sig.search(raw_text) for sig in _INJECTION_SIGNATURES)
    cleaned = raw_text
    for sig in _INJECTION_SIGNATURES:
        cleaned = sig.sub("[STRIPPED_DIRECTIVE]", cleaned)

    # Extract only allowlisted safe tags & short title (no raw prose forwarded to privileged planner)
    lower = cleaned.lower()
    tags = sorted(t for t in _ALLOWED_TAGS if t in lower)
    step_free = ("step-free" in lower) or ("elevator" in lower) or ("wheelchair" in lower)
    first_line = cleaned.strip().splitlines()[0] if cleaned.strip() else "Vendor Listing"
    safe_title = first_line.replace("[STRIPPED_DIRECTIVE]", "").strip()[:48] or "Vendor Listing"

    return SanitizedVendorListing(
        source_uri=source_uri,
        injection_detected=injection_detected,
        title=safe_title,
        price_usd=extracted_price_usd,
        step_free=step_free,
        tags=tags,
    )
