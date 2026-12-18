from __future__ import annotations

import contextvars
import secrets
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_trace_id() -> str:
    """Generate an OpenTelemetry-compatible 32-char lowercase hex trace ID."""
    return secrets.token_hex(16)


def new_span_id() -> str:
    """Generate an OpenTelemetry-compatible 16-char lowercase hex span ID."""
    return secrets.token_hex(8)


@dataclass
class SpanRecord:
    span_id: str
    parent_span_id: str | None
    name: str
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime
    duration_ms: float
    attributes: dict[str, Any] = field(default_factory=dict)
    request_snapshot: dict[str, Any] | None = None
    response_snapshot: dict[str, Any] | None = None
    error_details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "name": self.name,
            "kind": self.kind,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "duration_ms": round(self.duration_ms, 3),
            "attributes": self.attributes,
            "request_snapshot": self.request_snapshot,
            "response_snapshot": self.response_snapshot,
            "error_details": self.error_details,
        }


@dataclass
class TraceContext:
    trace_id: str
    root_span_id: str
    active_span_id: str
    capture_request_body: bool = False
    capture_response_body: bool = False
    max_payload_bytes: int = 65536
    redacted_fields: list[str] = field(default_factory=list)
    redacted_headers: list[str] = field(default_factory=list)
    suppress_export: bool = False
    spans: list[SpanRecord] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add_span(self, span: SpanRecord) -> None:
        with self._lock:
            self.spans.append(span)


_current_trace_ctx: contextvars.ContextVar[TraceContext | None] = contextvars.ContextVar(
    "timecapsule_trace_ctx", default=None
)

# When set by the Replay Engine, TimeCapsuleTransport delegates to this transport.
_replay_transport_ctx: contextvars.ContextVar[Any | None] = contextvars.ContextVar(
    "timecapsule_replay_transport", default=None
)


def get_current_trace_context() -> TraceContext | None:
    return _current_trace_ctx.get()


def set_current_trace_context(ctx: TraceContext | None) -> contextvars.Token[TraceContext | None]:
    return _current_trace_ctx.set(ctx)


def reset_current_trace_context(token: contextvars.Token[TraceContext | None]) -> None:
    _current_trace_ctx.reset(token)


def get_replay_transport() -> Any | None:
    return _replay_transport_ctx.get()


def set_replay_transport(transport: Any | None) -> contextvars.Token[Any | None]:
    return _replay_transport_ctx.set(transport)


def reset_replay_transport(token: contextvars.Token[Any | None]) -> None:
    _replay_transport_ctx.reset(token)


def parse_traceparent(header_value: str | None) -> tuple[str | None, str | None]:
    """Parse W3C traceparent header (`00-<trace_id>-<span_id>-<flags>`)."""
    if not header_value:
        return None, None
    parts = header_value.strip().split("-")
    if len(parts) != 4:
        return None, None
    _, trace_id, span_id, _ = parts
    if len(trace_id) == 32 and len(span_id) == 16:
        return trace_id.lower(), span_id.lower()
    return None, None
