from __future__ import annotations

import time
import traceback
from collections.abc import Awaitable, Callable
from typing import Any

from timecapsule.config import TimeCapsuleConfig
from timecapsule.context import (
    SpanRecord,
    TraceContext,
    new_span_id,
    new_trace_id,
    parse_traceparent,
    reset_current_trace_context,
    set_current_trace_context,
    utcnow,
)
from timecapsule.exporter import AsyncTraceExporter
from timecapsule.sanitizer import is_binary_or_streaming, sanitize_body, sanitize_headers

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


class TimeCapsuleMiddleware:
    """ASGI middleware capturing inbound requests and child span trees without blocking."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        config: TimeCapsuleConfig,
        exporter: AsyncTraceExporter,
    ) -> None:
        self.app = app
        self.config = config
        self.exporter = exporter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.config.enabled:
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "/")
        if any(path.startswith(prefix) for prefix in self.config.excluded_paths):
            await self.app(scope, receive, send)
            return

        raw_headers: list[tuple[bytes, bytes]] = list(scope.get("headers") or [])
        header_map = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in raw_headers}

        incoming_trace_id, incoming_parent_span = parse_traceparent(header_map.get("traceparent"))
        trace_id = incoming_trace_id or new_trace_id()
        root_span_id = new_span_id()

        suppress_export = header_map.get("x-timecapsule-replay") == "1"

        ctx = TraceContext(
            trace_id=trace_id,
            root_span_id=root_span_id,
            active_span_id=root_span_id,
            capture_request_body=self.config.capture_request_body,
            capture_response_body=self.config.capture_response_body,
            max_payload_bytes=self.config.max_payload_bytes,
            redacted_fields=list(self.config.redacted_fields),
            redacted_headers=list(self.config.redacted_headers),
            suppress_export=suppress_export,
        )
        token = set_current_trace_context(ctx)

        method = str(scope.get("method", "GET")).upper()
        query_bytes = scope.get("query_string") or b""
        query_string = query_bytes.decode("latin-1") if isinstance(query_bytes, bytes) else ""
        req_content_type = header_map.get("content-type")

        req_chunks: list[bytes] = []
        req_buffered_bytes = 0
        req_capture_limit = self.config.max_payload_bytes + 1
        should_buffer_req = self.config.capture_request_body and not is_binary_or_streaming(
            req_content_type
        )

        # Pre-read small JSON/text bodies so request payloads are captured even if a handler
        # does not explicitly consume `request.body()`.
        try:
            content_length = int(header_map.get("content-length", "0"))
        except ValueError:
            content_length = 0

        if should_buffer_req and 0 < content_length <= self.config.max_payload_bytes:
            body_parts: list[bytes] = []
            while True:
                msg = await receive()
                if msg.get("type") == "http.request":
                    part = msg.get("body", b"")
                    if part:
                        body_parts.append(part)
                    if not msg.get("more_body", False):
                        break
                else:
                    break
            full_req_body = b"".join(body_parts)
            req_chunks.append(full_req_body[:req_capture_limit])
            req_buffered_bytes = len(full_req_body)
            body_sent = False

            async def wrapped_receive() -> dict[str, Any]:
                nonlocal body_sent
                if not body_sent:
                    body_sent = True
                    return {"type": "http.request", "body": full_req_body, "more_body": False}
                return await receive()
        else:

            async def wrapped_receive() -> dict[str, Any]:
                nonlocal req_buffered_bytes
                message = await receive()
                if should_buffer_req and message.get("type") == "http.request":
                    body = message.get("body", b"")
                    if body and req_buffered_bytes < req_capture_limit:
                        remaining = req_capture_limit - req_buffered_bytes
                        req_chunks.append(body[:remaining])
                        req_buffered_bytes += len(body)
                return message

        status_code = 500
        resp_headers_raw: list[tuple[bytes, bytes]] = []
        resp_chunks: list[bytes] = []
        resp_buffered_bytes = 0
        resp_content_type: str | None = None

        async def wrapped_send(message: dict[str, Any]) -> None:
            nonlocal status_code, resp_headers_raw, resp_buffered_bytes, resp_content_type
            msg_type = message.get("type")
            if msg_type == "http.response.start":
                status_code = int(message.get("status", 200))
                resp_headers_raw = list(message.get("headers") or [])
                for hk, hv in resp_headers_raw:
                    if hk.decode("latin-1").lower() == "content-type":
                        resp_content_type = hv.decode("latin-1")
                # Inject correlation trace ID header for debugging and E2E linking
                has_header = any(
                    hk.decode("latin-1").lower() == "x-timecapsule-trace-id"
                    for hk, _ in resp_headers_raw
                )
                if not has_header:
                    resp_headers_raw.append((b"x-timecapsule-trace-id", trace_id.encode("ascii")))
                    message = {**message, "headers": resp_headers_raw}
            elif msg_type == "http.response.body":
                if self.config.capture_response_body and not is_binary_or_streaming(
                    resp_content_type
                ):
                    body = message.get("body", b"")
                    if body and resp_buffered_bytes < req_capture_limit:
                        remaining = req_capture_limit - resp_buffered_bytes
                        resp_chunks.append(body[:remaining])
                        resp_buffered_bytes += len(body)
            await send(message)

        started_at = utcnow()
        start_perf = time.perf_counter()
        error_details: dict[str, Any] | None = None

        try:
            await self.app(scope, wrapped_receive, wrapped_send)
        except Exception as exc:
            status_code = 500
            error_details = {
                "type": type(exc).__name__,
                "message": str(exc),
                "traceback": traceback.format_exc(limit=8),
            }
            raise
        finally:
            finished_at = utcnow()
            duration_ms = (time.perf_counter() - start_perf) * 1000.0
            reset_current_trace_context(token)

            trace_status = "error" if (status_code >= 500 or error_details is not None) else "ok"

            sanitized_req = {
                "method": method,
                "path": path,
                "query_string": query_string,
                "headers": sanitize_headers(raw_headers, self.config.redacted_headers),
                "body": sanitize_body(
                    b"".join(req_chunks),
                    req_content_type,
                    capture_enabled=self.config.capture_request_body,
                    max_payload_bytes=self.config.max_payload_bytes,
                    extra_redacted_fields=self.config.redacted_fields,
                ),
            }
            sanitized_resp = {
                "status_code": status_code,
                "headers": sanitize_headers(resp_headers_raw, self.config.redacted_headers),
                "body": sanitize_body(
                    b"".join(resp_chunks),
                    resp_content_type,
                    capture_enabled=self.config.capture_response_body,
                    max_payload_bytes=self.config.max_payload_bytes,
                    extra_redacted_fields=self.config.redacted_fields,
                ),
            }

            root_span = SpanRecord(
                span_id=root_span_id,
                parent_span_id=incoming_parent_span,
                name=f"{method} {path}",
                kind="server",
                status=trace_status,
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=duration_ms,
                attributes={
                    "http.method": method,
                    "http.route": path,
                    "http.status_code": status_code,
                },
                request_snapshot=sanitized_req,
                response_snapshot=sanitized_resp,
                error_details=error_details,
            )

            all_spans = [root_span.to_dict(), *[s.to_dict() for s in ctx.spans]]
            payload = {
                "trace_id": trace_id,
                "root_span_id": root_span_id,
                "service_name": self.config.service_name,
                "environment": self.config.environment,
                "sdk_version": self.config.sdk_version,
                "request_method": method,
                "request_path": path,
                "request_status": status_code,
                "started_at": started_at.isoformat(),
                "finished_at": finished_at.isoformat(),
                "duration_ms": round(duration_ms, 3),
                "status": trace_status,
                "sanitized_request_snapshot": sanitized_req,
                "sanitized_response_snapshot": sanitized_resp,
                "spans": all_spans,
            }

            if not suppress_export:
                self.exporter.enqueue(payload)
            else:
                # In replay mode, stash full trace spans on ASGI scope state if caller wants them.
                replay_collector = scope.get("timecapsule_replay_collector")
                if isinstance(replay_collector, dict):
                    replay_collector["trace"] = payload
