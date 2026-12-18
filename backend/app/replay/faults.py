from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

import httpx

from app.schemas.dto import FaultConfiguration


@dataclass
class FaultDecision:
    applied_fault: str | None = None
    delay_ms: int = 0
    override_status: int | None = None
    override_body: bytes | None = None
    raise_exception: Exception | None = None


def _should_target_call(
    fault: FaultConfiguration,
    call_index: int,
    url: str,
) -> bool:
    if fault.profile != "selected_dependency_failure":
        return True
    if fault.target_span_index is not None:
        return call_index == fault.target_span_index
    if fault.target_url_contains:
        return fault.target_url_contains.lower() in url.lower()
    return call_index == 0


async def evaluate_fault(
    fault: FaultConfiguration,
    *,
    request: httpx.Request,
    call_index: int,
    max_delay_ms: int = 10000,
) -> FaultDecision:
    """Evaluate deterministic fault injection for a single outbound dependency call."""
    if fault.profile == "normal":
        return FaultDecision()

    if not _should_target_call(fault, call_index, str(request.url)):
        return FaultDecision()

    delay = max(0, min(fault.delay_ms, max_delay_ms))
    if delay > 0:
        await asyncio.sleep(delay / 1000.0)

    if fault.profile == "injected_latency":
        applied_delay = delay if delay > 0 else min(500, max_delay_ms)
        if delay == 0:
            await asyncio.sleep(applied_delay / 1000.0)
        return FaultDecision(applied_fault="injected_latency", delay_ms=applied_delay)

    if fault.profile == "http_500":
        body = json.dumps(
            {
                "error": "Simulated HTTP 500 injected by TimeCapsule",
                "fault_profile": "http_500",
                "url": str(request.url),
            }
        ).encode("utf-8")
        return FaultDecision(
            applied_fault="http_500",
            delay_ms=delay,
            override_status=500,
            override_body=body,
        )

    if fault.profile == "connection_error":
        return FaultDecision(
            applied_fault="connection_error",
            delay_ms=delay,
            raise_exception=httpx.ConnectError(
                f"Simulated connection error injected by TimeCapsule for {request.url}",
                request=request,
            ),
        )

    if fault.profile == "timeout":
        return FaultDecision(
            applied_fault="timeout",
            delay_ms=delay,
            raise_exception=httpx.ReadTimeout(
                f"Simulated timeout injected by TimeCapsule for {request.url}",
                request=request,
            ),
        )

    if fault.profile == "custom_status":
        status = fault.custom_status_code or 503
        raw_body: Any = (
            fault.custom_response_body
            if fault.custom_response_body is not None
            else {
                "error": f"Simulated HTTP {status} injected by TimeCapsule",
                "fault_profile": "custom_status",
            }
        )
        body_bytes = (
            raw_body.encode("utf-8")
            if isinstance(raw_body, str)
            else json.dumps(raw_body).encode("utf-8")
        )
        return FaultDecision(
            applied_fault=f"custom_status:{status}",
            delay_ms=delay,
            override_status=status,
            override_body=body_bytes,
        )

    if fault.profile == "selected_dependency_failure":
        if fault.failure_mode == "connection_error":
            return FaultDecision(
                applied_fault="selected_dependency_failure:connection_error",
                delay_ms=delay,
                raise_exception=httpx.ConnectError(
                    f"Simulated targeted connection failure for {request.url}",
                    request=request,
                ),
            )
        if fault.failure_mode == "timeout":
            return FaultDecision(
                applied_fault="selected_dependency_failure:timeout",
                delay_ms=delay,
                raise_exception=httpx.ReadTimeout(
                    f"Simulated targeted timeout for {request.url}",
                    request=request,
                ),
            )
        status = fault.custom_status_code or 503
        raw_body = (
            fault.custom_response_body
            if fault.custom_response_body is not None
            else {
                "error": f"Simulated targeted dependency failure (HTTP {status})",
                "fault_profile": "selected_dependency_failure",
                "url": str(request.url),
            }
        )
        body_bytes = (
            raw_body.encode("utf-8")
            if isinstance(raw_body, str)
            else json.dumps(raw_body).encode("utf-8")
        )
        return FaultDecision(
            applied_fault=f"selected_dependency_failure:http_{status}",
            delay_ms=delay,
            override_status=status,
            override_body=body_bytes,
        )

    return FaultDecision()
