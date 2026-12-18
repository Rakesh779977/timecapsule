from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.repositories.replay_repo import ReplayRepository
from app.repositories.trace_repo import TraceRepository
from app.schemas.dto import ReplayJobCreateRequest, ReplayJobRead

router = APIRouter(tags=["replays"])


@router.post(
    "/traces/{trace_record_id}/replays",
    response_model=ReplayJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_replay_job(
    trace_record_id: str,
    payload: ReplayJobCreateRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> ReplayJobRead:
    trace = TraceRepository(db).get_trace_detail(trace_record_id)
    if trace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trace not found.")

    fault_dict = payload.fault_configuration.model_dump()
    fault_dict["target_app"] = payload.target_app

    job = ReplayRepository(db).create_job(
        trace_record_id=trace.id,
        fault_configuration=fault_dict,
        max_attempts=settings.worker_max_attempts,
    )
    return ReplayJobRead.model_validate(job)


@router.get("/traces/{trace_record_id}/replays", response_model=list[ReplayJobRead])
def list_trace_replays(
    trace_record_id: str,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> list[ReplayJobRead]:
    jobs = ReplayRepository(db).list_jobs_for_trace(trace_record_id)
    return [ReplayJobRead.model_validate(j) for j in jobs]


@router.get("/replays", response_model=list[ReplayJobRead])
def list_replays(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> list[ReplayJobRead]:
    jobs = ReplayRepository(db).list_recent_jobs(limit=limit)
    return [ReplayJobRead.model_validate(j) for j in jobs]


@router.get("/replays/{job_id}", response_model=ReplayJobRead)
def get_replay_job(
    job_id: str,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> ReplayJobRead:
    job = ReplayRepository(db).get_job(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Replay job not found.")
    return ReplayJobRead.model_validate(job)
