from __future__ import annotations

import json

import httpx
import pytest
from timecapsule import TimeCapsule

from demo.checkout_service.app.main import create_app


@pytest.mark.asyncio
async def test_checkout_service_scenarios_and_trace_capture() -> None:
    captured: list[dict] = []

    class _CaptureTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            captured.append(json.loads(request.read().decode("utf-8")))
            return httpx.Response(status_code=202, request=request)

    capsule = TimeCapsule(
        service_name="checkout-service",
        api_url="http://localhost:8000",
        api_key="tc_live_demo",
        capture_request_body=True,
        capture_response_body=True,
        exporter_client=httpx.Client(transport=_CaptureTransport()),
    )
    app = create_app(replay_mode=False, capsule=capsule)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://demo.local",
    ) as client:
        ok = await client.post("/scenarios/trigger/healthy")
        assert ok.status_code == 200
        assert ok.json()["total"] == 1020.0

        inv503 = await client.post("/scenarios/trigger/inventory_503")
        assert inv503.status_code == 503
        assert inv503.json()["attempts"] == 2

        timeout = await client.post("/scenarios/trigger/pricing_timeout")
        assert timeout.status_code == 504
        assert timeout.json()["reason"] == "pricing_timeout"

        recovered = await client.post("/scenarios/trigger/retry_recovered")
        assert recovered.status_code == 200
        assert recovered.json()["inventory_attempts"] == 2

        unexpected = await client.post("/scenarios/trigger/unexpected_response")
        assert unexpected.status_code == 502
        assert unexpected.json()["reason"] == "invalid_pricing_response"

    capsule.flush(timeout=5.0)
    capsule.shutdown(timeout=2.0)

    assert len(captured) == 5
    # inventory_503 should record 2 client spans (initial + retry)
    inv_trace = next(t for t in captured if t["request_status"] == 503)
    client_spans = [s for s in inv_trace["spans"] if s["kind"] == "client"]
    assert len(client_spans) == 2
