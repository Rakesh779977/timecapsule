from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import authenticate_ingestion_key, get_current_admin
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models.entities import APIKey
from app.repositories.trace_repo import TraceRepository
from app.schemas.dto import (
    DashboardMetricsResponse,
    ReplayJobRead,
    SpanRead,
    TraceDetailRead,
    TraceIngestRequest,
    TraceIngestResponse,
    TraceListItem,
    TraceListResponse,
)

router = APIRouter(tags=["traces"])


@router.post(
    "/ingest/traces",
    response_model=TraceIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def ingest_trace(
    payload: TraceIngestRequest,
    api_key: APIKey = Depends(authenticate_ingestion_key),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TraceIngestResponse:
    encoded_size = len(json.dumps(payload.model_dump(mode="json")).encode("utf-8"))
    if encoded_size > settings.max_payload_bytes * 4:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Trace payload exceeds maximum allowed ingestion size.",
        )

    trace_obj, span_count = TraceRepository(db).ingest_trace(api_key.project_id, payload)
    return TraceIngestResponse(
        id=trace_obj.id,
        trace_id=trace_obj.trace_id,
        service_id=trace_obj.service_id,
        span_count=span_count,
    )


@router.get("/dashboard/metrics", response_model=DashboardMetricsResponse)
def get_dashboard_metrics(
    project_id: str | None = None,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> DashboardMetricsResponse:
    metrics = TraceRepository(db).get_dashboard_metrics(project_id=project_id)
    return DashboardMetricsResponse(**metrics)


@router.get("/traces", response_model=TraceListResponse)
def list_traces(
    project_id: str | None = None,
    service_id: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    search: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> TraceListResponse:
    data = TraceRepository(db).list_traces(
        project_id=project_id,
        service_id=service_id,
        status=status_filter,
        search=search,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    return TraceListResponse(
        items=[TraceListItem(**item) for item in data["items"]],
        total=data["total"],
        page=data["page"],
        page_size=data["page_size"],
        total_pages=data["total_pages"],
    )


@router.get("/traces/{trace_record_id}", response_model=TraceDetailRead)
def get_trace_detail(
    trace_record_id: str,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> TraceDetailRead:
    trace = TraceRepository(db).get_trace_detail(trace_record_id)
    if trace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trace not found.")
    return TraceDetailRead(
        id=trace.id,
        project_id=trace.project_id,
        service_id=trace.service_id,
        service_name=trace.service.name if trace.service else "unknown",
        environment=trace.service.environment if trace.service else "unknown",
        trace_id=trace.trace_id,
        root_span_id=trace.root_span_id,
        request_method=trace.request_method,
        request_path=trace.request_path,
        request_status=trace.request_status,
        started_at=trace.started_at,
        finished_at=trace.finished_at,
        duration_ms=round(trace.duration_ms, 2),
        status=trace.status,
        sanitized_request_snapshot=trace.sanitized_request_snapshot,
        sanitized_response_snapshot=trace.sanitized_response_snapshot,
        spans=[SpanRead.model_validate(s) for s in trace.spans],
        replay_jobs=[ReplayJobRead.model_validate(j) for j in trace.replay_jobs],
    )


@router.delete(
    "/traces/{trace_record_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response
)
def delete_trace(
    trace_record_id: str,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> Response:
    deleted = TraceRepository(db).delete_trace(trace_record_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trace not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
