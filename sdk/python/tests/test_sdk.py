from __future__ import annotations

import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import Response
from timecapsule import TimeCapsule
from timecapsule.exporter import AsyncTraceExporter
from timecapsule.sanitizer import sanitize_body, sanitize_headers
from timecapsule.transport import TimeCapsuleTransport


def test_sanitizer_redaction_and_limits() -> None:
    headers = sanitize_headers(
        {
            "Authorization": "Bearer top-secret",
            "Cookie": "session=abc",
            "Set-Cookie": "id=123",
            "X-Custom-Token": "keep-unless-extra",
            "Content-Type": "application/json",
        },
        extra_redacted_headers=["x-custom-token"],
    )
    assert headers["Authorization"] == "[REDACTED]"
    assert headers["Cookie"] == "[REDACTED]"
    assert headers["Set-Cookie"] == "[REDACTED]"
    assert headers["X-Custom-Token"] == "[REDACTED]"
    assert headers["Content-Type"] == "application/json"

    body = sanitize_body(
        json.dumps({"user": "alice", "password": "123", "custom_secret_field": "xyz"}).encode(),
        "application/json",
        capture_enabled=True,
        max_payload_bytes=4096,
        extra_redacted_fields=["custom_secret_field"],
    )
    assert body["json"]["user"] == "alice"
    assert body["json"]["password"] == "[REDACTED]"
    assert body["json"]["custom_secret_field"] == "[REDACTED]"

    binary = sanitize_body(
        b"\x89PNG\r\n\x1a\n",
        "application/octet-stream",
        capture_enabled=True,
        max_payload_bytes=4096,
    )
    assert binary["captured"] is False
    assert binary["reason"] == "binary_or_streaming_skipped"

    oversized = sanitize_body(
        b"A" * 500,
        "text/plain",
        capture_enabled=True,
        max_payload_bytes=100,
    )
    assert oversized["truncated"] is True
    assert len(oversized["text"]) == 100


def test_exporter_queue_overflow_retries_and_shutdown() -> None:
    attempts = {"count": 0}

    class _FlakyTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            if attempts["count"] == 1:
                return httpx.Response(status_code=503, request=request)
            return httpx.Response(status_code=202, request=request)

    exporter = AsyncTraceExporter(
        api_url="http://localhost:8000",
        api_key="tc_live_test",
        queue_size=2,
        max_retries=2,
        client=httpx.Client(transport=_FlakyTransport()),
    )
    exporter.start()
    accepted = 0
    for i in range(10):
        if exporter.enqueue({"trace_id": f"{i:032x}"}):
            accepted += 1

    exporter.flush(timeout=5.0)
    exporter.shutdown(timeout=3.0)

    assert accepted >= 1
    assert exporter.exported_count + exporter.dropped_count == 10
    assert attempts["count"] >= 2


@pytest.mark.asyncio
async def test_middleware_httpx_transport_and_parent_child_propagation() -> None:
    exported: list[dict] = []

    class _CaptureTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            exported.append(json.loads(request.read().decode("utf-8")))
            return httpx.Response(status_code=202, request=request)

    class _DownstreamTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            # Verify traceparent propagation
            assert "traceparent" in request.headers
            return httpx.Response(
                status_code=200,
                json={"inventory": "ok", "api_key": "downstream-secret"},
                request=request,
            )

    capsule = TimeCapsule(
        service_name="orders-api",
        api_url="http://localhost:8000",
        api_key="tc_live_abc",
        capture_request_body=True,
        capture_response_body=True,
        exporter_client=httpx.Client(transport=_CaptureTransport()),
    )
    app = FastAPI()
    capsule.instrument(app)
    transport = TimeCapsuleTransport(base_transport=_DownstreamTransport())

    @app.post("/checkout")
    async def checkout() -> Response:
        with capsule.span("business.validate"):
            async with httpx.AsyncClient(transport=transport) as client:
                resp = await client.post(
                    "http://inv.internal/check", json={"sku": "S1", "token": "secret"}
                )
                return Response(content=resp.text, media_type="application/json")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://app.local"
    ) as client:
        r = await client.post(
            "/checkout",
            json={"order_id": "O1", "password": "pw"},
            headers={"Authorization": "Bearer user-jwt"},
        )
        assert r.status_code == 200
        trace_header = r.headers.get("x-timecapsule-trace-id")
        assert trace_header is not None

    capsule.flush(timeout=5.0)
    capsule.shutdown(timeout=2.0)

    assert len(exported) == 1
    trace = exported[0]
    assert trace["trace_id"] == trace_header
    assert trace["sanitized_request_snapshot"]["headers"]["authorization"] == "[REDACTED]"
    assert trace["sanitized_request_snapshot"]["body"]["json"]["password"] == "[REDACTED]"

    spans = trace["spans"]
    assert len(spans) == 3  # server root + internal validate + client http
    root = spans[0]
    internal = next(s for s in spans if s["kind"] == "internal")
    client_span = next(s for s in spans if s["kind"] == "client")

    assert internal["parent_span_id"] == root["span_id"]
    assert client_span["parent_span_id"] == internal["span_id"]
    assert client_span["request_snapshot"]["body"]["json"]["token"] == "[REDACTED]"
    assert client_span["response_snapshot"]["body"]["json"]["api_key"] == "[REDACTED]"
