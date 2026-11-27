"""Model Gateway: enforces OutboundModelPolicy, TokenBudgetManager, Validation & Fallback."""
from __future__ import annotations

from typing import Callable, Optional, Type, TypeVar

from pydantic import BaseModel

from ai.providers.base import BaseTextProvider, ProviderError, TextGenerationRequest, TextGenerationResponse
from ai.runtime.outbound_policy import OutboundModelDecision, OutboundModelPolicy
from ai.runtime.response_validator import ResponseValidationError, validate_structured_output
from ai.runtime.token_budget import TokenBudgetExceededError, TokenBudgetManager
from contracts.models import MemoryItem

T = TypeVar("T", bound=BaseModel)


class ModelGateway:
    """Single controlled gateway for all PersonalAgent LLM calls."""

    def __init__(
        self,
        provider: Optional[BaseTextProvider],
        outbound_policy: OutboundModelPolicy,
        token_budget: Optional[TokenBudgetManager] = None,
    ) -> None:
        self.provider = provider
        self.outbound_policy = outbound_policy
        self.token_budget = token_budget or TokenBudgetManager()
        self.fallback_count: int = 0
        self.provider_calls: int = 0

    def run_structured(
        self,
        user_id: str,
        purpose: str,
        allowed_fields: list[str],
        memories: list[MemoryItem],
        user_text: str,
        system_prompt: str,
        schema_cls: Type[T],
        deterministic_fallback: Callable[[OutboundModelDecision], T],
        max_output_tokens: int = 1024,
        temperature: float = 0.1,
    ) -> tuple[T, bool, Optional[TextGenerationResponse]]:
        """Execute outbound policy -> token budget -> provider -> schema validation,
        falling back deterministically on any failure or disabled provider.
        Returns (validated_model, used_fallback, raw_response).
        """
        decision = self.outbound_policy.prepare_outbound(
            user_id=user_id,
            purpose=purpose,
            allowed_fields=allowed_fields,
            memories=memories,
            user_text=user_text,
        )

        if not decision.allowed or self.provider is None or not self.provider.is_available():
            self.fallback_count += 1
            return deterministic_fallback(decision), True, None

        safe_prompt = (
            f"Authorized facts:\n"
            + ("\n".join(f"- {s}" for s in decision.sanitized_snippets) or "- None")
            + f"\n\nUser input:\n<data>{decision.sanitized_user_text}</data>"
        )
        est_tokens = self.token_budget.estimate_tokens(system_prompt + safe_prompt)

        try:
            self.token_budget.check_available(est_tokens, max_output_tokens)
            self.provider_calls += 1
            resp = self.provider.generate(
                TextGenerationRequest(
                    purpose=purpose,
                    system_prompt=system_prompt,
                    user_prompt=safe_prompt,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    json_schema=schema_cls.model_json_schema(),
                )
            )
            used = resp.usage.total_tokens or (est_tokens + self.token_budget.estimate_tokens(resp.text))
            self.token_budget.record_usage(used)
            parsed_obj = resp.parsed_json if resp.parsed_json is not None else resp.text
            validated = validate_structured_output(parsed_obj, schema_cls)
            return validated, False, resp
        except (ProviderError, ResponseValidationError, TokenBudgetExceededError):
            self.fallback_count += 1
            return deterministic_fallback(decision), True, None
