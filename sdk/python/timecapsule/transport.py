from __future__ import annotations

import time
from typing import Any, cast

import httpx

from timecapsule.context import (
    SpanRecord,
    get_current_trace_context,
    get_replay_transport,
    new_span_id,
    utcnow,
)
from timecapsule.sanitizer import is_binary_or_streaming, sanitize_body, sanitize_headers


def _extract_request_bytes(request: httpx.Request) -> bytes:
    try:
        return request.content
    except httpx.RequestNotRead:
        return b""


class TimeCapsuleTransport(httpx.AsyncBaseTransport):
    """Async HTTPX transport wrapper recording child spans and routing replay traffic."""

    def __init__(
        self,
        base_transport: httpx.AsyncBaseTransport | None = None,
        *,
        capture_request_body: bool = True,
        capture_response_body: bool = True,
        max_payload_bytes: int = 65536,
        propagate_traceparent: bool = True,
    ) -> None:
        self.base_transport = base_transport or httpx.AsyncHTTPTransport()
        self.capture_request_body = capture_request_body
        self.capture_response_body = capture_response_body
        self.max_payload_bytes = max_payload_bytes
        self.propagate_traceparent = propagate_traceparent

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        # During replay, never use base_transport (real network); route to replay transport.
        replay_transport = get_replay_transport()
        if replay_transport is not None:
            resp = await replay_transport.handle_async_request(request)
            return cast(httpx.Response, resp)

        ctx = get_current_trace_context()
        if ctx is None:
            return await self.base_transport.handle_async_request(request)

        span_id = new_span_id()
        parent_span_id = ctx.active_span_id
        previous_active = ctx.active_span_id
        ctx.active_span_id = span_id

        if self.propagate_traceparent and "traceparent" not in request.headers:
            request.headers["traceparent"] = f"00-{ctx.trace_id}-{span_id}-01"

        req_content_type = request.headers.get("content-type")
        req_bytes = b""
        if self.capture_request_body and not is_binary_or_streaming(req_content_type):
            try:
                req_bytes = await request.aread()
            except Exception:
                req_bytes = _extract_request_bytes(request)

        req_snapshot: dict[str, Any] = {
            "method": request.method.upper(),
            "url": str(request.url),
            "headers": sanitize_headers(dict(request.headers.items()), ctx.redacted_headers),
            "body": sanitize_body(
                req_bytes,
                req_content_type,
                capture_enabled=self.capture_request_body,
                max_payload_bytes=min(self.max_payload_bytes, ctx.max_payload_bytes),
                extra_redacted_fields=ctx.redacted_fields,
            ),
        }

        started_at = utcnow()
        start_perf = time.perf_counter()
        status_code: int | None = None
        resp_snapshot: dict[str, Any] | None = None
        error_details: dict[str, Any] | None = None
        span_status = "ok"

        try:
            response = await self.base_transport.handle_async_request(request)
            status_code = response.status_code
            resp_content_type = response.headers.get("content-type")

            if self.capture_response_body and not is_binary_or_streaming(resp_content_type):
                body_bytes = await response.aread()
                await response.aclose()
                response = httpx.Response(
                    status_code=response.status_code,
                    headers=response.headers,
                    content=body_bytes,
                    request=request,
                    extensions=response.extensions,
                )
            else:
                body_bytes = b""

            resp_snapshot = {
                "status_code": status_code,
                "headers": sanitize_headers(dict(response.headers.items()), ctx.redacted_headers),
                "body": sanitize_body(
                    body_bytes,
                    resp_content_type,
                    capture_enabled=self.capture_response_body,
                    max_payload_bytes=min(self.max_payload_bytes, ctx.max_payload_bytes),
                    extra_redacted_fields=ctx.redacted_fields,
                ),
            }
            if status_code >= 500:
                span_status = "error"
                error_details = {
                    "type": "HTTPStatusError",
                    "message": f"Upstream returned HTTP {status_code}",
                    "status_code": status_code,
                }
            return response
        except Exception as exc:
            span_status = "error"
            error_details = {
                "type": type(exc).__name__,
                "message": str(exc),
            }
            raise
        finally:
            finished_at = utcnow()
            duration_ms = (time.perf_counter() - start_perf) * 1000.0
            ctx.active_span_id = previous_active

            ctx.add_span(
                SpanRecord(
                    span_id=span_id,
                    parent_span_id=parent_span_id,
                    name=f"HTTP {request.method.upper()} {request.url.host}{request.url.path}",
                    kind="client",
                    status=span_status,
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_ms=duration_ms,
                    attributes={
                        "http.method": request.method.upper(),
                        "http.url": str(request.url),
                        "http.host": request.url.host,
                        "http.path": request.url.path,
                        "http.status_code": status_code,
                    },
                    request_snapshot=req_snapshot,
                    response_snapshot=resp_snapshot,
                    error_details=error_details,
                )
            )

    async def aclose(self) -> None:
        await self.base_transport.aclose()


class SyncTimeCapsuleTransport(httpx.BaseTransport):
    """Synchronous HTTPX transport wrapper recording child spans."""

    def __init__(
        self,
        base_transport: httpx.BaseTransport | None = None,
        *,
        capture_request_body: bool = True,
        capture_response_body: bool = True,
        max_payload_bytes: int = 65536,
        propagate_traceparent: bool = True,
    ) -> None:
        self.base_transport = base_transport or httpx.HTTPTransport()
        self.capture_request_body = capture_request_body
        self.capture_response_body = capture_response_body
        self.max_payload_bytes = max_payload_bytes
        self.propagate_traceparent = propagate_traceparent

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        replay_transport = get_replay_transport()
        if replay_transport is not None and hasattr(replay_transport, "handle_request"):
            resp = replay_transport.handle_request(request)
            return cast(httpx.Response, resp)

        ctx = get_current_trace_context()
        if ctx is None:
            return self.base_transport.handle_request(request)

        span_id = new_span_id()
        parent_span_id = ctx.active_span_id
        previous_active = ctx.active_span_id
        ctx.active_span_id = span_id

        if self.propagate_traceparent and "traceparent" not in request.headers:
            request.headers["traceparent"] = f"00-{ctx.trace_id}-{span_id}-01"

        req_content_type = request.headers.get("content-type")
        req_bytes = b""
        if self.capture_request_body and not is_binary_or_streaming(req_content_type):
            try:
                req_bytes = request.read()
            except Exception:
                req_bytes = _extract_request_bytes(request)

        req_snapshot: dict[str, Any] = {
            "method": request.method.upper(),
            "url": str(request.url),
            "headers": sanitize_headers(dict(request.headers.items()), ctx.redacted_headers),
            "body": sanitize_body(
                req_bytes,
                req_content_type,
                capture_enabled=self.capture_request_body,
                max_payload_bytes=min(self.max_payload_bytes, ctx.max_payload_bytes),
                extra_redacted_fields=ctx.redacted_fields,
            ),
        }

        started_at = utcnow()
        start_perf = time.perf_counter()
        status_code: int | None = None
        resp_snapshot: dict[str, Any] | None = None
        error_details: dict[str, Any] | None = None
        span_status = "ok"

        try:
            response = self.base_transport.handle_request(request)
            status_code = response.status_code
            resp_content_type = response.headers.get("content-type")

            if self.capture_response_body and not is_binary_or_streaming(resp_content_type):
                body_bytes = response.read()
                response.close()
                response = httpx.Response(
                    status_code=response.status_code,
                    headers=response.headers,
                    content=body_bytes,
                    request=request,
                    extensions=response.extensions,
                )
            else:
                body_bytes = b""

            resp_snapshot = {
                "status_code": status_code,
                "headers": sanitize_headers(dict(response.headers.items()), ctx.redacted_headers),
                "body": sanitize_body(
                    body_bytes,
                    resp_content_type,
                    capture_enabled=self.capture_response_body,
                    max_payload_bytes=min(self.max_payload_bytes, ctx.max_payload_bytes),
                    extra_redacted_fields=ctx.redacted_fields,
                ),
            }
            if status_code >= 500:
                span_status = "error"
                error_details = {
                    "type": "HTTPStatusError",
                    "message": f"Upstream returned HTTP {status_code}",
                    "status_code": status_code,
                }
            return response
        except Exception as exc:
            span_status = "error"
            error_details = {"type": type(exc).__name__, "message": str(exc)}
            raise
        finally:
            finished_at = utcnow()
            duration_ms = (time.perf_counter() - start_perf) * 1000.0
            ctx.active_span_id = previous_active
            ctx.add_span(
                SpanRecord(
                    span_id=span_id,
                    parent_span_id=parent_span_id,
                    name=f"HTTP {request.method.upper()} {request.url.host}{request.url.path}",
                    kind="client",
                    status=span_status,
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_ms=duration_ms,
                    attributes={
                        "http.method": request.method.upper(),
                        "http.url": str(request.url),
                        "http.host": request.url.host,
                        "http.path": request.url.path,
                        "http.status_code": status_code,
                    },
                    request_snapshot=req_snapshot,
                    response_snapshot=resp_snapshot,
                    error_details=error_details,
                )
            )

    def close(self) -> None:
        self.base_transport.close()
