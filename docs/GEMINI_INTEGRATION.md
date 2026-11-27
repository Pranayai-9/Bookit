# Gemini Integration & ADK Evaluation

## 1. Environment Configuration
All Gemini behavior is configured via environment variables (no hardcoded keys or models):
- `GEMINI_API_KEY`: API key for `google-genai` SDK.
- `GEMINI_ENABLED`: `"true"` / `"false"` (defaults to `true` only when `GEMINI_API_KEY` is set).
- `GEMINI_TEXT_MODEL`: Defaults to `gemini-2.5-flash`.
- `GEMINI_EMBEDDING_MODEL`: Defaults to `gemini-embedding-2`.
- `GEMINI_REQUEST_TIMEOUT`: Request timeout in seconds (default `15.0`).
- `GEMINI_MAX_OUTPUT_TOKENS`: Max output tokens cap (default `1024`).
- `GEMINI_MAX_RETRIES`: Retry count on transient errors (default `2`).

## 2. Google ADK Evaluation Decision
Google ADK was evaluated against Bookit's existing `PersonalAgent` architecture. We retained `PersonalAgent` + `ModelGateway` as the execution wrapper rather than delegating loop control to ADK, because `VaultCrypto` lock states, `OutboundModelPolicy`, `gate()`, and `PreferenceProposal` HMAC verification must remain strictly outside any LLM agent framework.

## 3. Dynamic Embedding Dimensions
`GeminiEmbeddingProvider` (`ai/providers/gemini_embeddings.py`) reads vector dimensions dynamically from the returned embedding payload and validates batch consistency and finite floats rather than hardcoding vector sizes.
