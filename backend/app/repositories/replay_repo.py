from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.entities import ReplayJob, ReplayResult


def utcnow() -> datetime:
    return datetime.now(UTC)


class ReplayRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_job(
        self,
        trace_record_id: str,
        fault_configuration: dict[str, Any],
        max_attempts: int = 3,
    ) -> ReplayJob:
        job = ReplayJob(
            trace_id=trace_record_id,
            status="pending",
            fault_configuration=fault_configuration,
            max_attempts=max_attempts,
        )
        self.db.add(job)
        self.db.commit()
        self.db.refresh(job)
        return job

    def get_job(self, job_id: str) -> ReplayJob | None:
        return self.db.scalar(
            select(ReplayJob)
            .where(ReplayJob.id == job_id)
            .options(selectinload(ReplayJob.result), selectinload(ReplayJob.trace))
        )

    def list_jobs_for_trace(self, trace_record_id: str) -> list[ReplayJob]:
        return list(
            self.db.scalars(
                select(ReplayJob)
                .where(ReplayJob.trace_id == trace_record_id)
                .options(selectinload(ReplayJob.result))
                .order_by(ReplayJob.created_at.desc())
            ).all()
        )

    def list_recent_jobs(self, limit: int = 50) -> list[ReplayJob]:
        return list(
            self.db.scalars(
                select(ReplayJob)
                .options(selectinload(ReplayJob.result))
                .order_by(ReplayJob.created_at.desc())
                .limit(limit)
            ).all()
        )

    def recover_expired_leases(self) -> int:
        """Re-queue or fail jobs whose worker lease expired before completion."""
        now = utcnow()
        expired_jobs = list(
            self.db.scalars(
                select(ReplayJob).where(
                    ReplayJob.status == "running",
                    ReplayJob.lease_expires_at.is_not(None),
                    ReplayJob.lease_expires_at < now,
                )
            ).all()
        )
        recovered = 0
        for job in expired_jobs:
            if job.attempts >= job.max_attempts:
                job.status = "failed"
                job.finished_at = now
                job.error_message = (
                    job.error_message or "Worker lease expired and max attempts exceeded."
                )
            else:
                job.status = "pending"
                job.worker_id = None
                job.lease_expires_at = None
                job.error_message = "Recovered after worker lease expiration."
            recovered += 1
        if recovered:
            self.db.commit()
        return recovered

    def claim_next_job(self, worker_id: str, lease_seconds: int = 60) -> ReplayJob | None:
        """Atomically claim one pending replay job using FOR UPDATE SKIP LOCKED on PostgreSQL."""
        now = utcnow()
        lease_until = now + timedelta(seconds=lease_seconds)
        dialect_name = self.db.bind.dialect.name if self.db.bind is not None else "sqlite"

        claimable_filter = and_(
            or_(
                ReplayJob.status == "pending",
                and_(
                    ReplayJob.status == "running",
                    ReplayJob.lease_expires_at.is_not(None),
                    ReplayJob.lease_expires_at < now,
                ),
            ),
            ReplayJob.attempts < ReplayJob.max_attempts,
        )

        if dialect_name == "postgresql":
            stmt = (
                select(ReplayJob)
                .where(claimable_filter)
                .order_by(ReplayJob.created_at.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            job = self.db.scalar(stmt)
            if job is None:
                self.db.rollback()
                return None

            job.status = "running"
            job.worker_id = worker_id
            job.started_at = job.started_at or now
            job.last_heartbeat_at = now
            job.lease_expires_at = lease_until
            job.attempts += 1
            self.db.commit()
            self.db.refresh(job)
            return job

        # SQLite fallback: conditional optimistic UPDATE ensures at most one worker claims a row.
        candidate_ids = list(
            self.db.scalars(
                select(ReplayJob.id)
                .where(claimable_filter)
                .order_by(ReplayJob.created_at.asc())
                .limit(5)
            ).all()
        )
        for job_id in candidate_ids:
            upd = (
                update(ReplayJob)
                .where(ReplayJob.id == job_id, claimable_filter)
                .values(
                    status="running",
                    worker_id=worker_id,
                    started_at=now,
                    last_heartbeat_at=now,
                    lease_expires_at=lease_until,
                    attempts=ReplayJob.attempts + 1,
                )
            )
            res = self.db.execute(upd)
            self.db.commit()
            if res.rowcount == 1:
                return self.get_job(job_id)
        return None

    def heartbeat(self, job_id: str, worker_id: str, lease_seconds: int = 60) -> bool:
        now = utcnow()
        lease_until = now + timedelta(seconds=lease_seconds)
        res = self.db.execute(
            update(ReplayJob)
            .where(
                ReplayJob.id == job_id,
                ReplayJob.worker_id == worker_id,
                ReplayJob.status == "running",
            )
            .values(last_heartbeat_at=now, lease_expires_at=lease_until)
        )
        self.db.commit()
        return res.rowcount == 1

    def complete_job(
        self,
        job_id: str,
        *,
        original_status: int,
        replayed_status: int,
        original_response: dict[str, Any],
        replayed_response: dict[str, Any],
        response_match: bool,
        differences: list[dict[str, Any]],
        dependency_matches: list[dict[str, Any]],
        execution_metadata: dict[str, Any],
    ) -> ReplayResult:
        now = utcnow()
        job = self.db.get(ReplayJob, job_id)
        if job is None:
            raise ValueError(f"ReplayJob {job_id} not found")

        job.status = "completed"
        job.finished_at = now
        job.lease_expires_at = None
        job.error_message = None

        existing = self.db.scalar(select(ReplayResult).where(ReplayResult.replay_job_id == job_id))
        if existing is not None:
            existing.original_status = original_status
            existing.replayed_status = replayed_status
            existing.original_response = original_response
            existing.replayed_response = replayed_response
            existing.response_match = response_match
            existing.differences = differences
            existing.dependency_matches = dependency_matches
            existing.execution_metadata = execution_metadata
            result = existing
        else:
            result = ReplayResult(
                replay_job_id=job_id,
                original_status=original_status,
                replayed_status=replayed_status,
                original_response=original_response,
                replayed_response=replayed_response,
                response_match=response_match,
                differences=differences,
                dependency_matches=dependency_matches,
                execution_metadata=execution_metadata,
            )
            self.db.add(result)

        self.db.commit()
        self.db.refresh(result)
        return result

    def fail_job(self, job_id: str, error_message: str) -> ReplayJob | None:
        now = utcnow()
        job = self.db.get(ReplayJob, job_id)
        if job is None:
            return None

        if job.attempts < job.max_attempts:
            job.status = "pending"
            job.worker_id = None
            job.lease_expires_at = None
            job.error_message = error_message
        else:
            job.status = "failed"
            job.finished_at = now
            job.lease_expires_at = None
            job.error_message = error_message

        self.db.commit()
        self.db.refresh(job)
        return job
