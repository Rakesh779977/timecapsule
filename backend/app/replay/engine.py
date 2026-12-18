from __future__ import annotations

import json
import time
import traceback
from typing import Any

import httpx
from timecapsule.context import reset_replay_transport, set_replay_transport
from timecapsule.sanitizer import sanitize_body, sanitize_headers

from app.replay.comparator import compare_executions
from app.replay.matcher import FixtureMatcher
from app.replay.registry import replay_registry
from app.replay.transport import ReplayTransport, block_real_network_calls
from app.schemas.dto import FaultConfiguration


def _build_replay_request_args(request_snapshot: dict[str, Any]) -> dict[str, Any]:
    method = str(request_snapshot.get("method", "GET")).upper()
    path = str(request_snapshot.get("path", "/"))
    query_string = str(request_snapshot.get("query_string") or "")
    url = f"{path}?{query_string}" if query_string else path

    raw_headers = request_snapshot.get("headers") or {}
    headers: dict[str, str] = {}
    for k, v in raw_headers.items():
        lowered = str(k).lower()
        if lowered in {"host", "content-length", "connection", "transfer-encoding"}:
            continue
        headers[str(k)] = str(v)
    # Prevent the instrumented app from re-exporting replay traces as live production traces
    headers["x-timecapsule-replay"] = "1"

    body_snap = request_snapshot.get("body") or {}
    content: bytes | None = None
    if isinstance(body_snap, dict):
        if body_snap.get("json") is not None:
            content = json.dumps(body_snap["json"]).encode("utf-8")
            headers.setdefault("content-type", "application/json")
        elif body_snap.get("text") is not None:
            content = str(body_snap["text"]).encode("utf-8")

    return {
        "method": method,
        "url": url,
        "headers": headers,
        "content": content,
    }


class ReplayEngine:
    """Executes deterministic replays of recorded traces against isolated ASGI applications."""

    def __init__(self, max_delay_ms: int = 10000) -> None:
        self.max_delay_ms = max_delay_ms

    async def execute_replay(
        self,
        *,
        trace_record: Any,
        spans: list[Any],
        fault_config: FaultConfiguration,
        target_app_name: str | None = None,
        asgi_app: Any | None = None,
    ) -> dict[str, Any]:
        app_name = target_app_name or (
            trace_record.service.name
            if getattr(trace_record, "service", None)
            else "checkout-service"
        )
        target_app = asgi_app if asgi_app is not None else replay_registry.get_app(app_name)

        matcher = FixtureMatcher.from_spans(spans)
        replay_transport = ReplayTransport(
            matcher=matcher,
            fault_config=fault_config,
            max_delay_ms=self.max_delay_ms,
        )

        req_snap = dict(trace_record.sanitized_request_snapshot or {})
        if not req_snap.get("method"):
            req_snap["method"] = trace_record.request_method
        if not req_snap.get("path"):
            req_snap["path"] = trace_record.request_path
        req_args = _build_replay_request_args(req_snap)

        start_perf = time.perf_counter()
        replayed_status = 500
        replayed_snapshot: dict[str, Any] = {}
        exception_info: dict[str, Any] | None = None

        token = set_replay_transport(replay_transport)
        try:
            with block_real_network_calls():
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=target_app),
                    base_url="http://replay.local",
                ) as client:
                    response = await client.request(
                        method=req_args["method"],
                        url=req_args["url"],
                        headers=req_args["headers"],
                        content=req_args["content"],
                    )
                    replayed_status = response.status_code
                    replayed_snapshot = {
                        "status_code": response.status_code,
                        "headers": sanitize_headers(dict(response.headers.items())),
                        "body": sanitize_body(
                            response.content,
                            response.headers.get("content-type"),
                            capture_enabled=True,
                            max_payload_bytes=262144,
                        ),
                    }
        except Exception as exc:
            replayed_status = 500
            exception_info = {
                "type": type(exc).__name__,
                "message": str(exc),
                "traceback": traceback.format_exc(limit=6),
            }
            replayed_snapshot = {
                "status_code": 500,
                "headers": {"content-type": "application/json"},
                "body": {
                    "captured": True,
                    "json": {"error": type(exc).__name__, "detail": str(exc)},
                },
            }
        finally:
            reset_replay_transport(token)

        replayed_duration_ms = round((time.perf_counter() - start_perf) * 1000.0, 2)
        original_response = dict(trace_record.sanitized_response_snapshot or {})
        original_status = int(trace_record.request_status)

        response_match, differences = compare_executions(
            original_status=original_status,
            replayed_status=replayed_status,
            original_response_snapshot=original_response,
            replayed_response_snapshot=replayed_snapshot,
            ignored_json_paths=fault_config.ignored_json_paths,
        )

        # Detect original root exception if present
        root_span = next(
            (s for s in spans if getattr(s, "span_id", None) == trace_record.root_span_id),
            None,
        )
        original_error = getattr(root_span, "error_details", None) if root_span else None

        unmatched_calls = [m for m in replay_transport.dependency_matches if not m["matched"]]
        execution_metadata = {
            "target_app": app_name,
            "fault_profile": fault_config.profile,
            "original_duration_ms": round(float(trace_record.duration_ms), 2),
            "replayed_duration_ms": replayed_duration_ms,
            "duration_delta_ms": round(replayed_duration_ms - float(trace_record.duration_ms), 2),
            "fixtures_total": len(matcher.fixtures),
            "fixtures_consumed": sum(1 for f in matcher.fixtures if f.consumed),
            "dependency_calls_count": len(replay_transport.dependency_matches),
            "unmatched_dependency_calls": len(unmatched_calls),
            "original_exception": original_error,
            "replayed_exception": exception_info,
            "network_isolated": True,
        }

        return {
            "original_status": original_status,
            "replayed_status": replayed_status,
            "original_response": original_response,
            "replayed_response": replayed_snapshot,
            "response_match": response_match,
            "differences": differences,
            "dependency_matches": replay_transport.dependency_matches,
            "execution_metadata": execution_metadata,
        }
