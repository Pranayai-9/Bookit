"""Composition & Probing Defense: Query Budget, Sticky Answers & Binary-Search Detection."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class PrivacyBudgetExceeded(PermissionError):
    """Raised when a requester exhausts its query budget for (requester, field, trip)."""


class AdaptiveProbeDetected(PermissionError):
    """Raised when consecutive numeric feasibility probes attempt binary-search bracketing."""


@dataclass
class PrivacyBudgetLedger:
    """Tracks per-(requester, field, trip) query counts, sticky cache, and probe sequences."""

    max_queries_per_field: int = 3
    _counts: dict[tuple[str, str, str], int] = field(default_factory=dict)
    _sticky_cache: dict[tuple[str, str, str, str], Any] = field(default_factory=dict)
    _probe_history: dict[tuple[str, str, str], list[tuple[float, bool]]] = field(default_factory=dict)

    def check_and_consume(
        self,
        requester: str,
        field_name: str,
        trip_id: str,
        query_fingerprint: str = "",
    ) -> tuple[bool, Any]:
        """Return (is_cached_hit, cached_value) or consume 1 budget unit.
        Sticky cache returns identical answers for identical queries without leaking via averaging.
        """
        cache_key = (requester, field_name, trip_id, query_fingerprint)
        if query_fingerprint and cache_key in self._sticky_cache:
            return True, self._sticky_cache[cache_key]

        key = (requester, field_name, trip_id)
        used = self._counts.get(key, 0)
        if used >= self.max_queries_per_field:
            raise PrivacyBudgetExceeded(
                f"PRIVACY BUDGET EXHAUSTED: {requester} exceeded {self.max_queries_per_field} "
                f"queries on '{field_name}' for trip '{trip_id}'."
            )
        self._counts[key] = used + 1
        return False, None

    def record_sticky(
        self,
        requester: str,
        field_name: str,
        trip_id: str,
        query_fingerprint: str,
        value: Any,
    ) -> None:
        if query_fingerprint:
            self._sticky_cache[(requester, field_name, trip_id, query_fingerprint)] = value

    def check_numeric_probe(
        self,
        requester: str,
        field_name: str,
        trip_id: str,
        threshold: float,
        feasible: bool,
    ) -> bool:
        """Detect adaptive binary-search bracketing across consecutive feasibility probes.
        If a requester probes a passing threshold and a failing threshold, then probes strictly
        between them to narrow the secret interval, reject with AdaptiveProbeDetected.
        """
        key = (requester, field_name, trip_id)
        hist = self._probe_history.setdefault(key, [])

        lows = [t for t, ok in hist if ok]
        highs = [t for t, ok in hist if not ok]
        if lows and highs:
            best_ok = max(lows)
            best_fail = min(highs)
            lo, hi = min(best_ok, best_fail), max(best_ok, best_fail)
            if lo < threshold < hi:
                raise AdaptiveProbeDetected(
                    f"ADAPTIVE PROBING BLOCKED: Binary-search bracketing detected on '{field_name}' "
                    f"({threshold} strictly inside [{lo}, {hi}])."
                )

        _, cached = self.check_and_consume(
            requester, field_name, trip_id, query_fingerprint=f"probe:{threshold}"
        )
        if cached is not None:
            return bool(cached)

        hist.append((threshold, feasible))
        self.record_sticky(requester, field_name, trip_id, f"probe:{threshold}", feasible)
        return feasible
