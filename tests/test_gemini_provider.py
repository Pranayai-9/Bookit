"""Tests for Provider-Agnostic AI Layer, GeminiTextProvider & GeminiEmbeddingProvider."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.providers.base import (
    EmbeddingRequest,
    ProviderMalformedOutputError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    TextGenerationRequest,
)
from ai.providers.gemini_embeddings import GeminiEmbeddingProvider
from ai.providers.gemini_text import GeminiTextProvider


class _FakeModels:
    def __init__(self, mode: str = "ok") -> None:
        self.mode = mode
        self.calls = 0

    def generate_content(self, model: str, contents: str, config: dict):
        self.calls += 1
        if self.mode == "timeout":
            raise TimeoutError("simulated socket timeout")
        if self.mode == "rate_limit":
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        if self.mode == "bad_json":
            return SimpleNamespace(text="{not valid json", usage_metadata=None)
        return SimpleNamespace(
            text='{"ok": true}',
            usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=8, total_token_count=20),
        )

    def embed_content(self, model: str, contents: list[str]):
        if self.mode == "bad_dim":
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1, 0.2]), SimpleNamespace(values=[0.1])])
        # Dynamic 4-dim vectors (never hardcoded in provider)
        return SimpleNamespace(
            model_version="v2",
            embeddings=[SimpleNamespace(values=[0.5, 0.5, 0.5, 0.5]) for _ in contents],
        )


def test_gemini_disabled_when_api_key_unset(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_ENABLED", raising=False)
    tp = GeminiTextProvider()
    ep = GeminiEmbeddingProvider()
    assert tp.is_available() is False
    assert ep.is_available() is False
    with pytest.raises(ProviderUnavailableError):
        tp.generate(TextGenerationRequest(purpose="test", system_prompt="s", user_prompt="u"))


def test_gemini_text_env_config_and_usage(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash")
    monkeypatch.setenv("GEMINI_ENABLED", "true")

    fake_client = SimpleNamespace(models=_FakeModels("ok"))
    tp = GeminiTextProvider(client=fake_client)
    assert tp.is_available() is True

    resp = tp.generate(
        TextGenerationRequest(
            purpose="extract",
            system_prompt="sys",
            user_prompt="usr",
            json_schema={"type": "object"},
        )
    )
    assert resp.parsed_json == {"ok": True}
    assert resp.model_id == "gemini-2.5-flash"
    assert resp.usage.total_tokens == 20


def test_gemini_error_normalization_timeout_ratelimit_malformed(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MAX_RETRIES", "0")

    with pytest.raises(ProviderTimeoutError):
        GeminiTextProvider(client=SimpleNamespace(models=_FakeModels("timeout"))).generate(
            TextGenerationRequest(purpose="t", system_prompt="s", user_prompt="u", max_retries=0)
        )

    with pytest.raises(ProviderRateLimitError):
        GeminiTextProvider(client=SimpleNamespace(models=_FakeModels("rate_limit"))).generate(
            TextGenerationRequest(purpose="t", system_prompt="s", user_prompt="u", max_retries=0)
        )

    with pytest.raises(ProviderMalformedOutputError):
        GeminiTextProvider(client=SimpleNamespace(models=_FakeModels("bad_json"))).generate(
            TextGenerationRequest(
                purpose="t", system_prompt="s", user_prompt="u", json_schema={"type": "object"}
            )
        )


def test_gemini_embeddings_dynamic_dimensions_and_validation(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-2")

    ep = GeminiEmbeddingProvider(client=SimpleNamespace(models=_FakeModels("ok")))
    res = ep.embed(EmbeddingRequest(texts=["vegan food", "step-free hotel"]))
    assert res.model_id == "gemini-embedding-2"
    assert res.dimensions == 4
    assert len(res.vectors) == 2

    ep_bad = GeminiEmbeddingProvider(client=SimpleNamespace(models=_FakeModels("bad_dim")))
    with pytest.raises(ProviderMalformedOutputError):
        ep_bad.embed(EmbeddingRequest(texts=["a", "b"]))
