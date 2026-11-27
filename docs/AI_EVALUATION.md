# Phase 4 AI Evaluation & Security Review

## 1. Evaluation Coverage (`E1`–`E15`)
- **E1–E4**: Natural language extraction, ambiguous preference clarification, budget contradiction detection, and temporary trip-override isolation (`tests/test_structured_extraction.py`).
- **E5, E15**: Invalid/fabricated itinerary facts rejected by `verify_explanation_grounding()` with deterministic fallback (`tests/test_structured_extraction.py`).
- **E6, E10–E12**: Malicious memory instructions, cross-user retrieval, passport/card/canary outbound redaction, and sensitive inference confirmation gate (`tests/test_ai_privacy.py`).
- **E7–E9, E13**: Malformed JSON, provider timeout, 429 rate-limit normalization, and token-budget exhaustion fallback (`tests/test_gemini_provider.py`, `tests/test_ai_fallback.py`).
- **E14**: Versioned embedding model & dimension migration (`tests/test_embedding_migration.py`).

## 2. Security Review Summary
- **External Model Boundary**: `OutboundModelPolicy` blocks `SECRET` records and redacts passports, payment cards, SSNs, emails, and `CANARY-*` tokens before any `BaseTextProvider` call, logging every decision to `AuditLog`.
- **Gate Authority Preserved**: LLM outputs never touch `PreferenceProposal` directly; all outbound group proposals still pass through `gate()` and require valid HMAC stamps.
- **Outstanding Risks**:
  - Live Gemini API calls require setting `GEMINI_API_KEY` in the runtime environment (without it, the system operates in deterministic fallback mode).
  - In multi-process cloud production, `VaultCrypto` should be backed by Cloud KMS/HSM and confidential compute TEEs rather than local process memory.
