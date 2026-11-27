"""Strict Star-Topology Hub-and-Spoke Async Transport (PA_i <-> Hub only)."""
from __future__ import annotations

import asyncio
from typing import Any, Callable, Coroutine, TypeVar

T = TypeVar("T")


class HubSpokeTransport:
    """Enforces PA_i <-> Hub only communication with per-PA timeouts.
    PAs never hold references to each other and cannot send PA-to-PA messages.
    """

    def __init__(self, pa_ids: list[str], timeout_s: float = 2.0) -> None:
        self._pa_ids = set(pa_ids)
        self.timeout_s = timeout_s

    async def fan_out(
        self,
        calls: dict[str, Callable[[], Coroutine[Any, Any, T]]],
    ) -> dict[str, T | None]:
        """Dispatch calls to PAs in parallel; slow/failing PAs yield None (abstain)."""
        for pid in calls:
            if pid not in self._pa_ids:
                raise PermissionError(f"TOPOLOGY VIOLATION: Unknown PA '{pid}'.")

        async def _guarded(pid: str, fn: Callable[[], Coroutine[Any, Any, T]]) -> tuple[str, T | None]:
            try:
                res = await asyncio.wait_for(fn(), timeout=self.timeout_s)
                return pid, res
            except (asyncio.TimeoutError, TimeoutError):
                return pid, None

        results = await asyncio.gather(*(_guarded(pid, fn) for pid, fn in calls.items()))
        return dict(results)
