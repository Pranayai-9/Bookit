# Phase 4 Architecture — Live AI Intelligence, Gemini Integration & Semantic Memory

## 1. Dependency & Execution-Flow Diagram

```
User Utterance / TripQuery
   │
   ▼
PersonalAgent (pa/agent.py)
   ├──► VaultCrypto + TieredMemoryVault / SemanticMemoryRetriever
   │       (Encrypted at rest -> ABAC check -> Temp in-PA decrypt -> Bounded slice -> Clear)
   │
   ├──► OutboundModelPolicy (ai/runtime/outbound_policy.py)
   │       (Drop SECRET -> Filter allowed_fields -> Redact passport/card/SSN/canary -> AuditLog)
   │
   ├──► ModelGateway (ai/runtime/model_gateway.py)
   │       ├──► TokenBudgetManager (ai/runtime/token_budget.py)
   │       ├──► BaseTextProvider -> GeminiTextProvider (ai/providers/gemini_text.py)
   │       ├──► ResponseValidator + Anti-Fabrication Grounding (ai/runtime/response_validator.py)
   │       └──► Deterministic Fallback (pa/intelligence.py) on unavailable/timeout/rate-limit/bad JSON
   │
   ├──► Owner Confirmation Gate (confirm_and_store_extraction)
   │
   └──► Deterministic Disclosure Gate (gate/gate.py + gate/policy.py)
           (L3 -> L2 -> L1 -> L0 + HMAC gate_stamp + SHA-256 AuditLog)
           │
           ▼
   PreferenceProposal ──► HubSpokeTransport ──► GroupOrchestrator (hub/orchestrator.py)
```

## 2. Where Deterministic Drafting Occurs
- `pa/agent.py::_default_local_drafter` remains the deterministic baseline for `PersonalAgent.handle_query()`.
- `pa/intelligence.py::_deterministic_extract` and `_deterministic_explanation` serve as deterministic fallbacks whenever Gemini is disabled, unavailable, times out, rate-limits, returns malformed JSON, violates schema, or exhausts token budgets.

## 3. Authority Boundaries
- **Gemini**: Interpretation, extraction, contextual reasoning, and grounded explanation only.
- **PersonalAgent + ModelGateway**: Outbound redaction, schema validation, confirmation gating, and fallback.
- **Disclosure Gate / OPA / Booking Saga**: Exclusive authority over disclosure, authorization, and payment.
