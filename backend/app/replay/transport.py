from __future__ import annotations

import contextlib
import json
import time
from collections.abc import Iterator
from typing import Any

import httpx

from app.replay.faults import evaluate_fault
from app.replay.matcher import FixtureMatcher
from app.schemas.dto import FaultConfiguration


class ReplayTransport(httpx.AsyncBaseTransport):
    """Isolated HTTPX transport serving recorded fixtures and deterministic fault injections."""

    def __init__(
        self,
        matcher: FixtureMatcher,
        fault_config: FaultConfiguration,
        *,
        max_delay_ms: int = 10000,
    ) -> None:
        self.matcher = matcher
        self.fault_config = fault_config
        self.max_delay_ms = max_delay_ms
        self.dependency_matches: list[dict[str, Any]] = []
        self._call_counter = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        call_index = self._call_counter
        self._call_counter += 1
        start_perf = time.perf_counter()

        try:
            body_bytes = await request.aread()
        except Exception:
            body_bytes = b""

        fixture, match_strategy = self.matcher.match(request.method, str(request.url), body_bytes)
        decision = await evaluate_fault(
            self.fault_config,
            request=request,
            call_index=call_index,
            max_delay_ms=self.max_delay_ms,
        )

        # 1. Fault injection raises simulated transport exception
        if decision.raise_exception is not None:
            elapsed_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
            self.dependency_matches.append(
                {
                    "call_index": call_index,
                    "method": request.method.upper(),
                    "url": str(request.url),
                    "matched": fixture is not None,
                    "fixture_span_id": fixture.span_id if fixture else None,
                    "match_strategy": match_strategy,
                    "fault_applied": decision.applied_fault,
                    "status_code": None,
                    "error": str(decision.raise_exception),
                    "duration_ms": elapsed_ms,
                }
            )
            raise decision.raise_exception

        # 2. Fault injection overrides HTTP status/body
        if decision.override_status is not None:
            elapsed_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
            self.dependency_matches.append(
                {
                    "call_index": call_index,
                    "method": request.method.upper(),
                    "url": str(request.url),
                    "matched": fixture is not None,
                    "fixture_span_id": fixture.span_id if fixture else None,
                    "match_strategy": match_strategy,
                    "fault_applied": decision.applied_fault,
                    "status_code": decision.override_status,
                    "error": f"Injected HTTP {decision.override_status}",
                    "duration_ms": elapsed_ms,
                }
            )
            return httpx.Response(
                status_code=decision.override_status,
                content=decision.override_body or b"",
                headers={
                    "content-type": "application/json",
                    "x-timecapsule-fault": decision.applied_fault or "1",
                },
                request=request,
            )

        # 3. Unmatched dependency request -> controlled diagnostic response, never real network
        if fixture is None:
            elapsed_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
            diagnostic = (
                "UNMATCHED_DEPENDENCY: no recorded fixture for "
                f"{request.method.upper()} {request.url}"
            )
            self.dependency_matches.append(
                {
                    "call_index": call_index,
                    "method": request.method.upper(),
                    "url": str(request.url),
                    "matched": False,
                    "fixture_span_id": None,
                    "match_strategy": "unmatched",
                    "fault_applied": decision.applied_fault,
                    "status_code": 502,
                    "error": diagnostic,
                    "duration_ms": elapsed_ms,
                }
            )
            return httpx.Response(
                status_code=502,
                content=json.dumps(
                    {
                        "error": "UNMATCHED_DEPENDENCY",
                        "message": diagnostic,
                        "method": request.method.upper(),
                        "url": str(request.url),
                    }
                ).encode("utf-8"),
                headers={
                    "content-type": "application/json",
                    "x-timecapsule-replay-mismatch": "true",
                },
                request=request,
            )

        # 4. If recorded fixture ended with a transport exception (timeout/connect error)
        if fixture.status_code is None and fixture.error_details:
            err_type = str(fixture.error_details.get("type", ""))
            err_msg = str(fixture.error_details.get("message", "Recorded transport failure"))
            elapsed_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
            self.dependency_matches.append(
                {
                    "call_index": call_index,
                    "method": request.method.upper(),
                    "url": str(request.url),
                    "matched": True,
                    "fixture_span_id": fixture.span_id,
                    "match_strategy": match_strategy,
                    "fault_applied": decision.applied_fault,
                    "status_code": None,
                    "error": f"Replayed recorded {err_type}: {err_msg}",
                    "duration_ms": elapsed_ms,
                }
            )
            if "Timeout" in err_type:
                raise httpx.ReadTimeout(err_msg, request=request)
            raise httpx.ConnectError(err_msg, request=request)

        # 5. Return recorded fixture HTTP response
        status_code = fixture.status_code or 200
        elapsed_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
        self.dependency_matches.append(
            {
                "call_index": call_index,
                "method": request.method.upper(),
                "url": str(request.url),
                "matched": True,
                "fixture_span_id": fixture.span_id,
                "match_strategy": match_strategy,
                "fault_applied": decision.applied_fault,
                "status_code": status_code,
                "error": None,
                "duration_ms": elapsed_ms,
            }
        )
        return httpx.Response(
            status_code=status_code,
            headers=fixture.response_headers,
            content=fixture.response_body_bytes,
            request=request,
        )


@contextlib.contextmanager
def block_real_network_calls() -> Iterator[None]:
    """Fail-safe guard blocking accidental uninstrumented HTTPX network calls during replay."""
    orig_async = httpx.AsyncHTTPTransport.handle_async_request
    orig_sync = httpx.HTTPTransport.handle_request

    async def _blocked_async(
        self: httpx.AsyncHTTPTransport, request: httpx.Request
    ) -> httpx.Response:
        raise RuntimeError(
            "TimeCapsule replay network isolation blocked real outbound call to "
            f"{request.method} {request.url}"
        )

    def _blocked_sync(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        raise RuntimeError(
            "TimeCapsule replay network isolation blocked real sync outbound call to "
            f"{request.method} {request.url}"
        )

    httpx.AsyncHTTPTransport.handle_async_request = _blocked_async  # type: ignore[method-assign]
    httpx.HTTPTransport.handle_request = _blocked_sync  # type: ignore[method-assign]
    try:
        yield
    finally:
        httpx.AsyncHTTPTransport.handle_async_request = orig_async  # type: ignore[method-assign]
        httpx.HTTPTransport.handle_request = orig_sync  # type: ignore[method-assign]
