"""Shared FastAPI Security Middleware, Rate Limiting & Workload Auth Dependencies."""
from __future__ import annotations

import time
import uuid
from typing import Callable, Optional

from fastapi import FastAPI, Header, HTTPException, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from shared.identity.workload import WorkloadAuthRegistry, WorkloadClaims, WorkloadIdentityError


class SecurityHeadersAndTraceMiddleware(BaseHTTPMiddleware):
    """Adds trace IDs, security headers, and enforces request-size limits."""

    def __init__(self, app: FastAPI, max_body_bytes: int = 262_144) -> None:
        super().__init__(app)
        self.max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        content_len = request.headers.get("content-length")
        if content_len and int(content_len) > self.max_body_bytes:
            raise HTTPException(status_code=413, detail="Request payload too large.")

        trace_id = request.headers.get("x-trace-id") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Trace-ID"] = trace_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response


class SlidingWindowRateLimiter:
    """In-memory per-client rate limiter for API Gateway and internal services."""

    def __init__(self, max_requests: int = 60, window_s: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_s = window_s
        self._hits: dict[str, list[float]] = {}

    def check(self, client_key: str) -> None:
        now = time.time()
        cutoff = now - self.window_s
        timestamps = [t for t in self._hits.get(client_key, []) if t > cutoff]
        if len(timestamps) >= self.max_requests:
            raise HTTPException(status_code=429, detail="Rate limit exceeded.")
        timestamps.append(now)
        self._hits[client_key] = timestamps


def verify_bearer_workload(
    registry: WorkloadAuthRegistry,
    expected_audience: str,
    required_scope: Optional[str] = None,
    authorization: Optional[str] = Header(default=None),
    x_service_name: Optional[str] = Header(default=None),
) -> WorkloadClaims:
    """Authenticate internal callers strictly via signed JWT; never trust X-Service-Name."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing Bearer workload token (self-declared headers are rejected).",
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        return registry.verify_token(
            token=token,
            expected_audience=expected_audience,
            required_scope=required_scope,
            enforce_replay=True,
        )
    except WorkloadIdentityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
