"""Token Budget Manager for bounded AI inference costs."""
from __future__ import annotations

from dataclasses import dataclass


class TokenBudgetExceededError(RuntimeError):
    """Raised when a session or call exceeds its configured token budget."""


@dataclass
class TokenBudgetManager:
    max_session_tokens: int = 16_000
    used_tokens: int = 0

    @staticmethod
    def estimate_tokens(text: str) -> int:
        return max(1, (len(text) + 3) // 4)

    def check_available(self, estimated_prompt_tokens: int, max_output_tokens: int) -> None:
        if self.used_tokens + estimated_prompt_tokens > self.max_session_tokens:
            raise TokenBudgetExceededError(
                f"Token budget exceeded: used={self.used_tokens}, "
                f"requested={estimated_prompt_tokens}, max={self.max_session_tokens}."
            )

    def record_usage(self, total_tokens: int) -> None:
        self.used_tokens += max(0, total_tokens)

    @property
    def remaining_tokens(self) -> int:
        return max(0, self.max_session_tokens - self.used_tokens)
