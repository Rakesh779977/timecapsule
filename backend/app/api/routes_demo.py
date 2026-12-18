from __future__ import annotations

import json
import os
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.database import get_db
from app.repositories.project_repo import ProjectRepository
from app.repositories.trace_repo import TraceRepository
from app.schemas.dto import TraceIngestRequest

router = APIRouter(prefix="/demo", tags=["demo"])

ALLOWED_SCENARIOS = {
    "healthy",
    "inventory_503",
    "pricing_timeout",
    "slow_dependency",
    "unexpected_response",
    "retry_recovered",
}


@router.post("/trigger/{scenario_name}")
async def trigger_demo_scenario(
    scenario_name: str,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> dict[str, Any]:
    """Run checkout-service with SDK instrumentation and ingest the captured trace."""
    if scenario_name not in ALLOWED_SCENARIOS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown scenario '{scenario_name}'. Allowed: {sorted(ALLOWED_SCENARIOS)}",
        )

    demo_url = os.environ.get("DEMO_SERVICE_URL")
    if demo_url:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(f"{demo_url.rstrip('/')}/scenarios/trigger/{scenario_name}")
            return {
                "scenario": scenario_name,
                "status_code": resp.status_code,
                "trace_id": resp.headers.get("x-timecapsule-trace-id"),
                "response": resp.json(),
            }

    # In-process genuine SDK execution when running standalone/single-container
    from timecapsule import TimeCapsule

    from demo.checkout_service.app.main import create_app

    proj_repo = ProjectRepository(db)
    project = proj_repo.get_project_by_name("TimeCapsule Demo")
    if project is None:
        project = proj_repo.create_project(
            name="TimeCapsule Demo",
            description="Default project for the checkout-service interactive demonstration.",
        )

    captured_payloads: list[dict[str, Any]] = []

    class _CaptureTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            captured_payloads.append(json.loads(request.read().decode("utf-8")))
            return httpx.Response(status_code=202, json={"status": "captured"}, request=request)

    sync_client = httpx.Client(transport=_CaptureTransport())
    capsule = TimeCapsule(
        service_name="checkout-service",
        environment="development",
        api_url="http://localhost:8000",
        api_key="tc_live_demo_internal",
        capture_request_body=True,
        capture_response_body=True,
        exporter_client=sync_client,
    )
    demo_app = create_app(replay_mode=False, capsule=capsule)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=demo_app),
        base_url="http://demo.local",
    ) as client:
        resp = await client.post(f"/scenarios/trigger/{scenario_name}")

    capsule.flush(timeout=5.0)
    capsule.shutdown(timeout=2.0)

    ingested_trace_id: str | None = None
    if captured_payloads:
        ingest_dto = TraceIngestRequest.model_validate(captured_payloads[0])
        trace_obj, _ = TraceRepository(db).ingest_trace(project.id, ingest_dto)
        ingested_trace_id = trace_obj.id

    return {
        "scenario": scenario_name,
        "status_code": resp.status_code,
        "trace_record_id": ingested_trace_id,
        "trace_id": resp.headers.get("x-timecapsule-trace-id"),
        "response": resp.json(),
    }
