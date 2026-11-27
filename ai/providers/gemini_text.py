"""Google Gemini Text Provider using google-genai SDK with env config and retries."""
from __future__ import annotations

import json
import os
import time
from typing import Any, Optional

from ai.providers.base import (
    BaseTextProvider,
    ProviderError,
    ProviderMalformedOutputError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    TextGenerationRequest,
    TextGenerationResponse,
    TokenUsage,
)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class GeminiTextProvider(BaseTextProvider):
    """Gemini text/JSON provider configured solely via environment variables."""

    provider_name = "gemini"

    def __init__(self, client: Optional[Any] = None) -> None:
        self._injected_client = client

    @property
    def api_key(self) -> str:
        return os.environ.get("GEMINI_API_KEY", "").strip()

    @property
    def default_model(self) -> str:
        return os.environ.get("GEMINI_TEXT_MODEL", "gemini-2.5-flash").strip()

    @property
    def default_timeout(self) -> float:
        return float(os.environ.get("GEMINI_REQUEST_TIMEOUT", "15.0"))

    @property
    def default_max_tokens(self) -> int:
        return int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "1024"))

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
            raise ProviderUnavailableError("Gemini text provider is disabled or GEMINI_API_KEY is unset.")
        try:
            from google import genai
        except ImportError as exc:
            raise ProviderUnavailableError("google-genai SDK is not installed.") from exc
        return genai.Client(api_key=self.api_key)

    def generate(self, request: TextGenerationRequest) -> TextGenerationResponse:
        client = self._get_client()
        model_id = request.model or self.default_model
        max_tokens = min(request.max_output_tokens, self.default_max_tokens)
        retries = min(request.max_retries, self.default_retries)

        last_err: Optional[Exception] = None
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                config: dict[str, Any] = {
                    "temperature": request.temperature,
                    "max_output_tokens": max_tokens,
                    "system_instruction": request.system_prompt,
                }
                if request.json_schema is not None:
                    config["response_mime_type"] = "application/json"

                resp = client.models.generate_content(
                    model=model_id,
                    contents=request.user_prompt,
                    config=config,
                )
                latency_ms = (time.perf_counter() - t0) * 1000.0
                raw_text = getattr(resp, "text", None) or ""
                parsed: Optional[dict[str, Any] | list[Any]] = None
                if request.json_schema is not None:
                    try:
                        parsed = json.loads(raw_text)
                    except json.JSONDecodeError as exc:
                        raise ProviderMalformedOutputError(
                            f"Gemini returned invalid JSON: {exc}"
                        ) from exc

                usage_meta = getattr(resp, "usage_metadata", None)
                usage = TokenUsage(
                    prompt_tokens=int(getattr(usage_meta, "prompt_token_count", 0) or 0),
                    completion_tokens=int(getattr(usage_meta, "candidates_token_count", 0) or 0),
                    total_tokens=int(getattr(usage_meta, "total_token_count", 0) or 0),
                )
                return TextGenerationResponse(
                    text=raw_text,
                    parsed_json=parsed,
                    model_id=model_id,
                    provider_name=self.provider_name,
                    usage=usage,
                    latency_ms=round(latency_ms, 2),
                    used_fallback=False,
                )
            except ProviderMalformedOutputError:
                raise
            except TimeoutError as exc:
                last_err = ProviderTimeoutError(f"Gemini timeout on attempt {attempt + 1}: {exc}")
            except Exception as exc:
                msg = str(exc).lower()
                if "429" in msg or "rate" in msg or "quota" in msg or "resource_exhausted" in msg:
                    last_err = ProviderRateLimitError(f"Gemini rate limit: {exc}")
                elif "timeout" in msg or "timed out" in msg:
                    last_err = ProviderTimeoutError(f"Gemini timeout: {exc}")
                else:
                    last_err = ProviderError(f"Gemini error: {exc}")
            if attempt < retries:
                time.sleep(min(0.25 * (2**attempt), 1.0))

        assert last_err is not None
        raise last_err
