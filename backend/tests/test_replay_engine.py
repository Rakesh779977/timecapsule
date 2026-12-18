from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from app.replay.comparator import compare_executions, diff_json_values
from app.replay.engine import ReplayEngine
from app.replay.matcher import FixtureMatcher
from app.schemas.dto import FaultConfiguration
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from timecapsule import TimeCapsule
from timecapsule.transport import TimeCapsuleTransport


def _make_span(
    span_id: str,
    method: str,
    url: str,
    req_body: dict | None,
    resp_status: int | None,
    resp_body: dict | None,
    offset_ms: int = 10,
    error_details: dict | None = None,
) -> SimpleNamespace:
    now = datetime.now(UTC)
    return SimpleNamespace(
        span_id=span_id,
        parent_span_id="root000000000001",
        name=f"HTTP {method} {url}",
        kind="client",
        status="error" if (resp_status and resp_status >= 500) or error_details else "ok",
        started_at=now + timedelta(milliseconds=offset_ms),
        finished_at=now + timedelta(milliseconds=offset_ms + 5),
        duration_ms=5.0,
        attributes={"http.method": method, "http.url": url, "http.status_code": resp_status},
        request_snapshot={
            "method": method,
            "url": url,
            "headers": {"content-type": "application/json"},
            "body": {"captured": True, "json": req_body}
            if req_body is not None
            else {"captured": True, "json": None},
        },
        response_snapshot=(
            {
                "status_code": resp_status,
                "headers": {"content-type": "application/json"},
                "body": {"captured": True, "json": resp_body},
            }
            if resp_status is not None
            else None
        ),
        error_details=error_details,
    )


def test_fixture_matcher_fifo_duplicate_calls_and_unmatched() -> None:
    spans = [
        _make_span(
            "s1", "POST", "http://inv.local/check?b=2&a=1", {"sku": "X"}, 503, {"attempt": 1}, 10
        ),
        _make_span(
            "s2", "POST", "http://inv.local/check?a=1&b=2", {"sku": "X"}, 200, {"attempt": 2}, 20
        ),
    ]
    matcher = FixtureMatcher.from_spans(spans)

    f1, strat1 = matcher.match("POST", "http://inv.local/check?a=1&b=2", b'{"sku":"X"}')
    assert f1 is not None and f1.span_id == "s1" and strat1 == "exact_method_url_body_fifo"

    f2, strat2 = matcher.match("POST", "http://inv.local/check?b=2&a=1", b'{"sku":"X"}')
    assert f2 is not None and f2.span_id == "s2"

    f3, strat3 = matcher.match("POST", "http://inv.local/check?a=1&b=2", b'{"sku":"X"}')
    assert f3 is None and strat3 == "unmatched"


def test_json_diff_and_ignored_paths() -> None:
    orig = {
        "order_id": "ORD-1",
        "status": "success",
        "total": 1200,
        "timestamp": "2026-01-01T00:00:00Z",
        "meta": {"region": "us-east"},
    }
    rep = {
        "order_id": "ORD-1",
        "status": "failed",
        "total": 0,
        "timestamp": "2026-12-12T00:00:00Z",
        "extra_field": True,
    }
    diffs = diff_json_values(orig, rep, ignored_paths=["$.timestamp"])
    paths = {d["path"]: d["type"] for d in diffs}
    assert "$.timestamp" not in paths
    assert paths["$.status"] == "changed"
    assert paths["$.total"] == "changed"
    assert paths["$.meta"] == "missing"
    assert paths["$.extra_field"] == "unexpected"

    matched, _ = compare_executions(
        original_status=200,
        replayed_status=200,
        original_response_snapshot={"body": {"json": {"ts": "a", "val": 1}}},
        replayed_response_snapshot={"body": {"json": {"ts": "b", "val": 1}}},
        ignored_json_paths=["$.ts"],
    )
    assert matched is True


@pytest.mark.asyncio
async def test_replay_engine_all_fault_profiles_and_network_isolation() -> None:
    app = FastAPI()
    capsule = TimeCapsule(service_name="test-svc", enabled=False)
    capsule.instrument(app)

    # Purposely use an unmocked base transport to prove replay NEVER touches the network
    transport = TimeCapsuleTransport(base_transport=httpx.AsyncHTTPTransport())

    @app.post("/order")
    async def place_order() -> JSONResponse:
        async with httpx.AsyncClient(transport=transport, timeout=1.0) as client:
            try:
                inv = await client.post("http://unresolvable.invalid/inventory", json={"sku": "A"})
                if inv.status_code >= 500:
                    return JSONResponse(
                        status_code=503, content={"status": "failed", "step": "inventory"}
                    )
                price = await client.post("http://unresolvable.invalid/pricing", json={"sku": "A"})
                if price.status_code >= 500:
                    return JSONResponse(
                        status_code=502, content={"status": "failed", "step": "pricing"}
                    )
                return JSONResponse(
                    status_code=200, content={"status": "ok", "total": price.json()["total"]}
                )
            except httpx.TimeoutException:
                return JSONResponse(
                    status_code=504, content={"status": "failed", "reason": "timeout"}
                )
            except httpx.ConnectError:
                return JSONResponse(
                    status_code=502, content={"status": "failed", "reason": "connect_error"}
                )

    @app.post("/unmatched")
    async def unmatched_call() -> JSONResponse:
        async with httpx.AsyncClient(transport=transport, timeout=1.0) as client:
            res = await client.get("http://never-recorded.invalid/missing")
            return JSONResponse(status_code=res.status_code, content=res.json())

    datetime.now(UTC)
    trace = SimpleNamespace(
        id="t1",
        root_span_id="root000000000001",
        request_method="POST",
        request_path="/order",
        request_status=200,
        duration_ms=25.0,
        service=SimpleNamespace(name="test-svc"),
        sanitized_request_snapshot={
            "method": "POST",
            "path": "/order",
            "headers": {"content-type": "application/json"},
            "body": {"captured": True, "json": {}},
        },
        sanitized_response_snapshot={
            "status_code": 200,
            "headers": {"content-type": "application/json"},
            "body": {"captured": True, "json": {"status": "ok", "total": 500}},
        },
    )
    spans = [
        _make_span(
            "c1",
            "POST",
            "http://unresolvable.invalid/inventory",
            {"sku": "A"},
            200,
            {"ok": True},
            5,
        ),
        _make_span(
            "c2",
            "POST",
            "http://unresolvable.invalid/pricing",
            {"sku": "A"},
            200,
            {"total": 500},
            15,
        ),
    ]

    engine = ReplayEngine(max_delay_ms=1000)

    # 1. Normal replay matches exactly without hitting network
    normal = await engine.execute_replay(
        trace_record=trace,
        spans=spans,
        fault_config=FaultConfiguration(profile="normal"),
        asgi_app=app,
    )
    assert normal["replayed_status"] == 200
    assert normal["response_match"] is True
    assert len(normal["dependency_matches"]) == 2
    assert all(m["matched"] for m in normal["dependency_matches"])

    # 2. HTTP 500 fault
    f500 = await engine.execute_replay(
        trace_record=trace,
        spans=spans,
        fault_config=FaultConfiguration(profile="http_500"),
        asgi_app=app,
    )
    assert f500["replayed_status"] == 503
    assert f500["response_match"] is False

    # 3. Connection error fault
    fconn = await engine.execute_replay(
        trace_record=trace,
        spans=spans,
        fault_config=FaultConfiguration(profile="connection_error"),
        asgi_app=app,
    )
    assert fconn["replayed_status"] == 502
    assert fconn["replayed_response"]["body"]["json"]["reason"] == "connect_error"

    # 4. Timeout fault
    ftimeout = await engine.execute_replay(
        trace_record=trace,
        spans=spans,
        fault_config=FaultConfiguration(profile="timeout"),
        asgi_app=app,
    )
    assert ftimeout["replayed_status"] == 504

    # 5. Injected latency
    flat = await engine.execute_replay(
        trace_record=trace,
        spans=spans,
        fault_config=FaultConfiguration(profile="injected_latency", delay_ms=40),
        asgi_app=app,
    )
    assert flat["replayed_status"] == 200
    assert flat["execution_metadata"]["replayed_duration_ms"] >= 40.0

    # 6. Custom status
    fcust = await engine.execute_replay(
        trace_record=trace,
        spans=spans,
        fault_config=FaultConfiguration(profile="custom_status", custom_status_code=503),
        asgi_app=app,
    )
    assert fcust["replayed_status"] == 503

    # 7. Selected dependency failure targeting pricing only
    fsel = await engine.execute_replay(
        trace_record=trace,
        spans=spans,
        fault_config=FaultConfiguration(
            profile="selected_dependency_failure",
            target_url_contains="pricing",
            failure_mode="timeout",
        ),
        asgi_app=app,
    )
    assert fsel["replayed_status"] == 504
    assert fsel["dependency_matches"][0]["status_code"] == 200
    assert fsel["dependency_matches"][1]["fault_applied"] == "selected_dependency_failure:timeout"

    # 8. Unmatched request returns controlled diagnostic without network access
    trace_unmatched = SimpleNamespace(
        **{**trace.__dict__, "request_method": "POST", "request_path": "/unmatched"}
    )
    trace_unmatched.sanitized_request_snapshot = {
        "method": "POST",
        "path": "/unmatched",
        "headers": {},
        "body": {},
    }
    unmatched = await engine.execute_replay(
        trace_record=trace_unmatched,
        spans=[],
        fault_config=FaultConfiguration(profile="normal"),
        asgi_app=app,
    )
    assert unmatched["replayed_status"] == 502
    assert unmatched["dependency_matches"][0]["matched"] is False
    assert unmatched["dependency_matches"][0]["match_strategy"] == "unmatched"
