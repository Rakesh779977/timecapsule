from __future__ import annotations

import atexit
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
from starlette.applications import Starlette

from timecapsule.config import TimeCapsuleConfig
from timecapsule.context import (
    SpanRecord,
    get_current_trace_context,
    new_span_id,
    utcnow,
)
from timecapsule.exporter import AsyncTraceExporter
from timecapsule.middleware import TimeCapsuleMiddleware
from timecapsule.sanitizer import sanitize_data


class TimeCapsule:
    """Main TimeCapsule SDK entry point for instrumenting FastAPI/Starlette applications."""

    def __init__(
        self,
        service_name: str | None = None,
        api_url: str | None = None,
        api_key: str | None = None,
        *,
        environment: str | None = None,
        enabled: bool | None = None,
        capture_request_body: bool | None = None,
        capture_response_body: bool | None = None,
        max_payload_bytes: int | None = None,
        redacted_fields: list[str] | None = None,
        redacted_headers: list[str] | None = None,
        queue_size: int | None = None,
        max_retries: int | None = None,
        excluded_paths: list[str] | None = None,
        exporter_client: httpx.Client | None = None,
    ) -> None:
        cfg = TimeCapsuleConfig()
        if service_name is not None:
            cfg.service_name = service_name
        if api_url is not None:
            cfg.api_url = api_url
        if api_key is not None:
            cfg.api_key = api_key
        if environment is not None:
            cfg.environment = environment
        if enabled is not None:
            cfg.enabled = enabled
        if capture_request_body is not None:
            cfg.capture_request_body = capture_request_body
        if capture_response_body is not None:
            cfg.capture_response_body = capture_response_body
        if max_payload_bytes is not None:
            cfg.max_payload_bytes = max_payload_bytes
        if redacted_fields is not None:
            cfg.redacted_fields = list(redacted_fields)
        if redacted_headers is not None:
            cfg.redacted_headers = list(redacted_headers)
        if queue_size is not None:
            cfg.queue_size = queue_size
        if max_retries is not None:
            cfg.max_retries = max_retries
        if excluded_paths is not None:
            cfg.excluded_paths = list(excluded_paths)

        self.config = cfg
        self.exporter = AsyncTraceExporter(
            api_url=cfg.api_url,
            api_key=cfg.api_key,
            queue_size=cfg.queue_size,
            timeout_seconds=cfg.export_timeout_seconds,
            max_retries=cfg.max_retries,
            enabled=cfg.enabled,
            client=exporter_client,
        )
        self._instrumented_apps: set[int] = set()
        atexit.register(self.shutdown)

    def instrument(self, app: Starlette) -> None:
        """Attach TimeCapsule ASGI middleware and shutdown flush to a FastAPI/Starlette app."""
        app_id = id(app)
        if app_id in self._instrumented_apps:
            return
        self._instrumented_apps.add(app_id)
        self.exporter.start()
        app.add_middleware(TimeCapsuleMiddleware, config=self.config, exporter=self.exporter)
        app.add_event_handler("shutdown", self.shutdown)

    @contextmanager
    def span(
        self,
        name: str,
        *,
        attributes: dict[str, Any] | None = None,
    ) -> Iterator[SpanRecord | None]:
        """Record an internal child span preserving parent-child context."""
        ctx = get_current_trace_context()
        if ctx is None:
            yield None
            return

        span_id = new_span_id()
        parent_span_id = ctx.active_span_id
        previous_active = ctx.active_span_id
        ctx.active_span_id = span_id

        started_at = utcnow()
        start_perf = time.perf_counter()
        record = SpanRecord(
            span_id=span_id,
            parent_span_id=parent_span_id,
            name=name,
            kind="internal",
            status="ok",
            started_at=started_at,
            finished_at=started_at,
            duration_ms=0.0,
            attributes=sanitize_data(attributes or {}, ctx.redacted_fields),
        )
        try:
            yield record
        except Exception as exc:
            record.status = "error"
            record.error_details = {"type": type(exc).__name__, "message": str(exc)}
            raise
        finally:
            record.finished_at = utcnow()
            record.duration_ms = (time.perf_counter() - start_perf) * 1000.0
            ctx.active_span_id = previous_active
            ctx.add_span(record)

    def flush(self, timeout: float = 5.0) -> bool:
        return self.exporter.flush(timeout=timeout)

    def shutdown(self, timeout: float = 5.0) -> None:
        self.exporter.flush(timeout=timeout)
        self.exporter.shutdown(timeout=timeout)
