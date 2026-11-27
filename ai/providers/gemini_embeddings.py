"""Google Gemini Embedding Provider with dynamic dimension detection and env config."""
from __future__ import annotations

import math
import os
import time
from typing import Any, Optional

from ai.providers.base import (
    BaseEmbeddingProvider,
    EmbeddingRequest,
    EmbeddingResponse,
    ProviderError,
    ProviderMalformedOutputError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    TokenUsage,
)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class GeminiEmbeddingProvider(BaseEmbeddingProvider):
    """Gemini embedding provider using gemini-embedding-2 by default (never hardcodes dims)."""

    provider_name = "gemini"

    def __init__(self, client: Optional[Any] = None) -> None:
        self._injected_client = client

    @property
    def api_key(self) -> str:
        return os.environ.get("GEMINI_API_KEY", "").strip()

    @property
    def default_model(self) -> str:
        return os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2").strip()

    @property
    def default_retries(self) -> int:
        return int(os.environ.get("GEMINI_MAX_RETRIES", "2"))

    def is_available(self) -> bool:
        enabled = _env_bool("GEMINI_ENABLED", default=bool(self.api_key))
        return enabled and (bool(self.api_key) or self._injected_client is not None)

    def _get_client(self) -> Any:
        if self._injected_client is not None:
            return self._injected_client
        if not self.is_available():
            raise ProviderUnavailableError(
                "Gemini embedding provider is disabled or GEMINI_API_KEY is unset."
            )
        try:
            from google import genai
        except ImportError as exc:
            raise ProviderUnavailableError("google-genai SDK is not installed.") from exc
        return genai.Client(api_key=self.api_key)

    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        if not request.texts:
            return EmbeddingResponse(
                vectors=[],
                provider_name=self.provider_name,
                model_id=request.model or self.default_model,
                model_version="v1",
                dimensions=0,
            )

        client = self._get_client()
        model_id = request.model or self.default_model
        retries = min(request.max_retries, self.default_retries)
        last_err: Optional[Exception] = None

        for attempt in range(retries + 1):
            try:
                resp = client.models.embed_content(model=model_id, contents=request.texts)
                raw_embeddings = getattr(resp, "embeddings", None) or []
                vectors: list[list[float]] = []
                for emb in raw_embeddings:
                    vals = list(getattr(emb, "values", []) or [])
                    if not vals or any(not math.isfinite(float(x)) for x in vals):
                        raise ProviderMalformedOutputError("Gemini returned empty or non-finite embedding.")
                    vectors.append([float(x) for x in vals])

                if len(vectors) != len(request.texts):
                    raise ProviderMalformedOutputError(
                        f"Embedding count mismatch: expected {len(request.texts)}, got {len(vectors)}."
                    )

                dims = len(vectors[0])
                if any(len(v) != dims for v in vectors):
                    raise ProviderMalformedOutputError("Inconsistent vector dimensions in batch.")

                return EmbeddingResponse(
                    vectors=vectors,
                    provider_name=self.provider_name,
                    model_id=model_id,
                    model_version=str(getattr(resp, "model_version", "v1") or "v1"),
                    dimensions=dims,
                    usage=TokenUsage(total_tokens=sum(max(1, len(t) // 4) for t in request.texts)),
                    used_fallback=False,
                )
            except ProviderMalformedOutputError:
                raise
            except TimeoutError as exc:
                last_err = ProviderTimeoutError(f"Gemini embedding timeout: {exc}")
            except Exception as exc:
                msg = str(exc).lower()
                if "429" in msg or "rate" in msg or "quota" in msg or "resource_exhausted" in msg:
                    last_err = ProviderRateLimitError(f"Gemini embedding rate limit: {exc}")
                elif "timeout" in msg or "timed out" in msg:
                    last_err = ProviderTimeoutError(f"Gemini embedding timeout: {exc}")
                else:
                    last_err = ProviderError(f"Gemini embedding error: {exc}")
            if attempt < retries:
                time.sleep(min(0.25 * (2**attempt), 1.0))

        assert last_err is not None
        raise last_err
