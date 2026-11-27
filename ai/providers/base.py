"""Provider-agnostic AI interfaces for text generation and embeddings."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ProviderError(RuntimeError):
    """Base normalized provider error."""


class ProviderUnavailableError(ProviderError):
    """Provider disabled, missing credentials, or unreachable."""


class ProviderTimeoutError(ProviderError):
    """Provider request timed out."""


class ProviderRateLimitError(ProviderError):
    """Provider rate limit / quota exceeded."""


class ProviderMalformedOutputError(ProviderError):
    """Provider returned invalid JSON or violated expected structure."""


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class TextGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: str
    system_prompt: str
    user_prompt: str
    model: Optional[str] = None
    temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=1024, ge=1, le=8192)
    json_schema: Optional[dict[str, Any]] = None
    timeout_s: float = Field(default=15.0, gt=0.0)
    max_retries: int = Field(default=2, ge=0, le=5)


class TextGenerationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    parsed_json: Optional[dict[str, Any] | list[Any]] = None
    model_id: str
    provider_name: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    used_fallback: bool = False


class EmbeddingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texts: list[str]
    model: Optional[str] = None
    timeout_s: float = Field(default=15.0, gt=0.0)
    max_retries: int = Field(default=2, ge=0, le=5)


class EmbeddingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vectors: list[list[float]]
    provider_name: str
    model_id: str
    model_version: str
    dimensions: int
    usage: TokenUsage = Field(default_factory=TokenUsage)
    used_fallback: bool = False


class BaseTextProvider(ABC):
    """Abstract text-generation provider."""

    provider_name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if provider is configured and enabled."""

    @abstractmethod
    def generate(self, request: TextGenerationRequest) -> TextGenerationResponse:
        """Execute text/JSON generation with timeout, retries, and normalized errors."""


class BaseEmbeddingProvider(ABC):
    """Abstract embedding provider."""

    provider_name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if embedding provider is configured and enabled."""

    @abstractmethod
    def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        """Generate embeddings and report dynamic vector dimensions and version."""
