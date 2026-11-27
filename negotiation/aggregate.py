"""Deterministic Nash Social Welfare + Least-Misery Social Choice Aggregator."""
from __future__ import annotations

import math
from typing import Any, Optional


def _gini(values: list[float]) -> float:
    n = len(values)
    if n <= 1 or sum(values) == 0:
        return 0.0
    sorted_v = sorted(values)
    cum = sum((2 * (i + 1) - n - 1) * v for i, v in enumerate(sorted_v))
    return round(cum / (n * sum(sorted_v)), 4)


def aggregate(
    U: dict[str, list[Optional[float]]],
    weights: Optional[list[float]] = None,
    alpha: float = 0.5,
    equity_floor: float = 0.50,
) -> dict[str, Any]:
    """Rank candidate options using fairness-weighted Nash Social Welfare.

    - Any hard veto (u_i <= 0.0) removes the option from winning (status='VETOED').
    - Abstain (None) is excluded without blocking the group, and flagged.
    - Tie-breaker: highest minimum utility (least_misery).
    """
    rankings: list[dict[str, Any]] = []

    for opt, us in U.items():
        abstains = sum(1 for u in us if u is None)
        valid_pairs = [
            (u, weights[i] if weights and i < len(weights) else 1.0)
            for i, u in enumerate(us)
            if u is not None
        ]
        if not valid_pairs:
            rankings.append(
                {
                    "option_id": opt,
                    "score": 0.0,
                    "nash": 0.0,
                    "least_misery": 0.0,
                    "mean": 0.0,
                    "gini": 0.0,
                    "abstains": abstains,
                    "status": "ALL_ABSTAINED",
                }
            )
            continue

        v = [u for u, _w in valid_pairs]
        w = [wt for _u, wt in valid_pairs]
        mean = sum(v) / len(v)
        mn = min(v)

        if any(u <= 0.0 for u in v):
            nash = 0.0
            score = 0.0
            status = "VETOED"
        else:
            w_sum = sum(w) or 1.0
            nash = math.exp(sum((wt / w_sum) * math.log(max(u, 1e-6)) for u, wt in valid_pairs))
            score = alpha * nash + (1.0 - alpha) * mn
            status = "EQUITABLE_CANDIDATE" if mn >= equity_floor else "NEEDS_COMPROMISE"

        rankings.append(
            {
                "option_id": opt,
                "score": round(score, 4),
                "nash": round(nash, 4),
                "least_misery": round(mn, 4),
                "mean": round(mean, 4),
                "gini": _gini(v),
                "abstains": abstains,
                "status": status,
            }
        )

    rankings.sort(
        key=lambda r: (r["status"] != "VETOED", r["score"], r["least_misery"]),
        reverse=True,
    )
    winner = rankings[0] if rankings and rankings[0]["status"] == "EQUITABLE_CANDIDATE" else None
    return {"winner": winner, "rankings": rankings}
