"""OpenTelemetry Observability with Mandatory ChannelFirewall Redaction."""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Any, Iterator

from opentelemetry import trace

from gate.firewall import ChannelFirewall

_tracer = trace.get_tracer("bookit.phase6")


class RedactingTelemetryRecorder:
    """Emits OpenTelemetry spans and redacted operational metrics."""

    def __init__(self, firewall: ChannelFirewall | None = None) -> None:
        self.firewall = firewall or ChannelFirewall()
        self.spans: list[dict[str, Any]] = []

    @contextmanager
    def span(self, name: str, attributes: dict[str, Any] | None = None) -> Iterator[None]:
        t0 = time.perf_counter()
        safe_attrs = self.firewall.redact_log_record(attributes or {})
        with _tracer.start_as_current_span(name) as otel_span:
            for k, v in safe_attrs.items():
                if isinstance(v, (str, int, float, bool)):
                    otel_span.set_attribute(k, v)
            yield
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        self.spans.append({"name": name, "attributes": safe_attrs, "latency_ms": elapsed_ms})
