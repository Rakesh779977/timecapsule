from __future__ import annotations

import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.entities import ReplayJob, Span, Trace
from app.repositories.project_repo import ProjectRepository
from app.schemas.dto import TraceIngestRequest

SENSITIVE_HEADER_KEYS = {
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
    "x-auth-token",
    "x-csrf-token",
}

SENSITIVE_FIELD_TOKENS = {
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "private_key",
    "card_number",
    "cvv",
    "ssn",
}


def sanitize_snapshot(
    value: Any,
    extra_redacted_fields: set[str] | None = None,
    *,
    max_depth: int = 12,
) -> Any:
    """Defense-in-depth server-side redaction of headers and sensitive fields."""
    if max_depth <= 0:
        return "[TRUNCATED]"
    redacted_tokens = SENSITIVE_FIELD_TOKENS | (extra_redacted_fields or set())

    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if key_lower == "headers" and isinstance(v, dict):
                sanitized[k] = {
                    hk: ("[REDACTED]" if str(hk).lower() in SENSITIVE_HEADER_KEYS else hv)
                    for hk, hv in v.items()
                }
            elif any(tok in key_lower for tok in redacted_tokens):
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = sanitize_snapshot(v, extra_redacted_fields, max_depth=max_depth - 1)
        return sanitized
    if isinstance(value, list):
        return [
            sanitize_snapshot(item, extra_redacted_fields, max_depth=max_depth - 1)
            for item in value
        ]
    return value


class TraceRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def ingest_trace(self, project_id: str, payload: TraceIngestRequest) -> tuple[Trace, int]:
        project_repo = ProjectRepository(self.db)
        project = project_repo.get_project(project_id)
        extra_fields: set[str] = set()
        if project and isinstance(project.capture_config, dict):
            raw_fields = project.capture_config.get("redacted_fields", [])
            if isinstance(raw_fields, list):
                extra_fields = {str(f).lower() for f in raw_fields}

        service = project_repo.upsert_service(
            project_id=project_id,
            name=payload.service_name,
            environment=payload.environment,
            sdk_version=payload.sdk_version,
        )

        # Idempotent upsert by (project_id, trace_id) so exporter retries remain safe.
        existing = self.db.scalar(
            select(Trace).where(Trace.project_id == project_id, Trace.trace_id == payload.trace_id)
        )
        req_snap = sanitize_snapshot(payload.sanitized_request_snapshot, extra_fields)
        resp_snap = sanitize_snapshot(payload.sanitized_response_snapshot, extra_fields)

        if existing is not None:
            existing.service_id = service.id
            existing.root_span_id = payload.root_span_id
            existing.request_method = payload.request_method.upper()
            existing.request_path = payload.request_path
            existing.request_status = payload.request_status
            existing.started_at = payload.started_at
            existing.finished_at = payload.finished_at
            existing.duration_ms = payload.duration_ms
            existing.status = payload.status
            existing.sanitized_request_snapshot = req_snap
            existing.sanitized_response_snapshot = resp_snap
            self.db.execute(delete(Span).where(Span.trace_id == existing.id))
            trace_obj = existing
        else:
            trace_obj = Trace(
                project_id=project_id,
                service_id=service.id,
                trace_id=payload.trace_id,
                root_span_id=payload.root_span_id,
                request_method=payload.request_method.upper(),
                request_path=payload.request_path,
                request_status=payload.request_status,
                started_at=payload.started_at,
                finished_at=payload.finished_at,
                duration_ms=payload.duration_ms,
                status=payload.status,
                sanitized_request_snapshot=req_snap,
                sanitized_response_snapshot=resp_snap,
            )
            self.db.add(trace_obj)
            self.db.flush()

        spans_to_add: list[Span] = []
        for s in payload.spans:
            spans_to_add.append(
                Span(
                    trace_id=trace_obj.id,
                    span_id=s.span_id,
                    parent_span_id=s.parent_span_id,
                    name=s.name,
                    kind=s.kind,
                    status=s.status,
                    started_at=s.started_at,
                    finished_at=s.finished_at,
                    duration_ms=s.duration_ms,
                    attributes=sanitize_snapshot(s.attributes, extra_fields),
                    request_snapshot=sanitize_snapshot(s.request_snapshot, extra_fields)
                    if s.request_snapshot is not None
                    else None,
                    response_snapshot=sanitize_snapshot(s.response_snapshot, extra_fields)
                    if s.response_snapshot is not None
                    else None,
                    error_details=sanitize_snapshot(s.error_details, extra_fields)
                    if s.error_details is not None
                    else None,
                )
            )
        self.db.add_all(spans_to_add)
        self.db.commit()
        self.db.refresh(trace_obj)
        return trace_obj, len(spans_to_add)

    def get_trace_detail(self, trace_record_id: str) -> Trace | None:
        return self.db.scalar(
            select(Trace)
            .where(Trace.id == trace_record_id)
            .options(
                selectinload(Trace.service),
                selectinload(Trace.spans),
                selectinload(Trace.replay_jobs).selectinload(ReplayJob.result),
            )
        )

    def list_traces(
        self,
        *,
        project_id: str | None = None,
        service_id: str | None = None,
        status: str | None = None,
        search: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        filters: list[Any] = []
        if project_id:
            filters.append(Trace.project_id == project_id)
        if service_id:
            filters.append(Trace.service_id == service_id)
        if status:
            filters.append(Trace.status == status)
        if date_from:
            filters.append(Trace.started_at >= date_from)
        if date_to:
            filters.append(Trace.started_at <= date_to)
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Trace.trace_id.ilike(pattern),
                    Trace.request_path.ilike(pattern),
                    Trace.request_method.ilike(pattern),
                )
            )

        count_stmt = select(func.count(Trace.id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)

        offset = (page - 1) * page_size
        stmt = (
            select(Trace)
            .options(selectinload(Trace.service))
            .order_by(Trace.started_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        if filters:
            stmt = stmt.where(*filters)

        traces = list(self.db.scalars(stmt).all())
        trace_ids = [t.id for t in traces]

        span_counts: dict[str, int] = {}
        replay_counts: dict[str, int] = {}
        if trace_ids:
            for tid, cnt in self.db.execute(
                select(Span.trace_id, func.count(Span.id))
                .where(Span.trace_id.in_(trace_ids))
                .group_by(Span.trace_id)
            ).all():
                span_counts[tid] = int(cnt)
            for tid, cnt in self.db.execute(
                select(ReplayJob.trace_id, func.count(ReplayJob.id))
                .where(ReplayJob.trace_id.in_(trace_ids))
                .group_by(ReplayJob.trace_id)
            ).all():
                replay_counts[tid] = int(cnt)

        items = [
            {
                "id": t.id,
                "project_id": t.project_id,
                "service_id": t.service_id,
                "service_name": t.service.name if t.service else "unknown",
                "environment": t.service.environment if t.service else "unknown",
                "trace_id": t.trace_id,
                "root_span_id": t.root_span_id,
                "request_method": t.request_method,
                "request_path": t.request_path,
                "request_status": t.request_status,
                "started_at": t.started_at,
                "finished_at": t.finished_at,
                "duration_ms": round(t.duration_ms, 2),
                "status": t.status,
                "span_count": span_counts.get(t.id, 0),
                "replay_count": replay_counts.get(t.id, 0),
            }
            for t in traces
        ]

        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def delete_trace(self, trace_record_id: str) -> bool:
        trace = self.db.get(Trace, trace_record_id)
        if trace is None:
            return False
        self.db.delete(trace)
        self.db.commit()
        return True

    def purge_expired_traces(self, project_id: str, retention_days: int) -> int:
        cutoff = datetime.now(UTC) - timedelta(days=retention_days)
        res = self.db.execute(
            delete(Trace).where(Trace.project_id == project_id, Trace.started_at < cutoff)
        )
        self.db.commit()
        return int(res.rowcount or 0)

    def get_dashboard_metrics(self, project_id: str | None = None) -> dict[str, Any]:
        trace_filter = [Trace.project_id == project_id] if project_id else []

        total_traces, ok_traces, err_traces, avg_latency = self.db.execute(
            select(
                func.count(Trace.id),
                func.count(Trace.id).filter(Trace.status == "ok"),
                func.count(Trace.id).filter(Trace.status == "error"),
                func.coalesce(func.avg(Trace.duration_ms), 0.0),
            ).where(*trace_filter)
        ).one()

        durations = list(
            self.db.scalars(
                select(Trace.duration_ms).where(*trace_filter).order_by(Trace.duration_ms.asc())
            ).all()
        )
        p95 = 0.0
        if durations:
            idx = min(len(durations) - 1, int(math.ceil(0.95 * len(durations))) - 1)
            p95 = float(durations[idx])

        replay_stmt = select(func.count(ReplayJob.id))
        if project_id:
            replay_stmt = replay_stmt.join(Trace, ReplayJob.trace_id == Trace.id).where(
                Trace.project_id == project_id
            )
        total_replays = int(self.db.scalar(replay_stmt) or 0)

        # Slowest span operations
        slow_stmt = (
            select(
                Span.name,
                Span.kind,
                func.count(Span.id).label("call_count"),
                func.avg(Span.duration_ms).label("avg_ms"),
                func.max(Span.duration_ms).label("max_ms"),
                func.count(Span.id).filter(Span.status == "error").label("error_count"),
            )
            .join(Trace, Span.trace_id == Trace.id)
            .where(*trace_filter)
            .group_by(Span.name, Span.kind)
            .order_by(func.avg(Span.duration_ms).desc())
            .limit(6)
        )
        slowest_operations = [
            {
                "name": row.name,
                "kind": row.kind,
                "call_count": int(row.call_count),
                "avg_duration_ms": round(float(row.avg_ms or 0.0), 2),
                "max_duration_ms": round(float(row.max_ms or 0.0), 2),
                "error_count": int(row.error_count),
            }
            for row in self.db.execute(slow_stmt).all()
        ]

        # Recent traces
        recent = self.list_traces(project_id=project_id, page=1, page_size=8)["items"]

        # Service health summary
        services_raw = ProjectRepository(self.db).list_services_with_stats(project_id=project_id)
        service_health = []
        for s in services_raw:
            total = s["trace_count"]
            errs = s["error_count"]
            err_rate = (errs / total) if total > 0 else 0.0
            if err_rate >= 0.4:
                health = "failing"
            elif err_rate >= 0.1:
                health = "degraded"
            else:
                health = "healthy"
            service_health.append(
                {
                    "service_id": s["id"],
                    "service_name": s["name"],
                    "environment": s["environment"],
                    "sdk_version": s["sdk_version"],
                    "last_seen_at": s["last_seen_at"],
                    "total_traces": total,
                    "error_traces": errs,
                    "avg_duration_ms": s["avg_duration_ms"],
                    "health": health,
                }
            )

        # Trace volume grouped by hour bucket over recent traces
        all_recent_stmt = (
            select(Trace.started_at, Trace.status, Trace.duration_ms)
            .where(*trace_filter)
            .order_by(Trace.started_at.asc())
            .limit(500)
        )
        buckets: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"total": 0, "ok": 0, "error": 0, "dur_sum": 0.0}
        )
        for started_at, st, dur in self.db.execute(all_recent_stmt).all():
            dt = started_at if started_at.tzinfo else started_at.replace(tzinfo=UTC)
            bucket_label = dt.strftime("%m-%d %H:00")
            b = buckets[bucket_label]
            b["total"] += 1
            if st == "error":
                b["error"] += 1
            else:
                b["ok"] += 1
            b["dur_sum"] += float(dur or 0.0)

        trace_volume = [
            {
                "bucket": label,
                "total": b["total"],
                "ok": b["ok"],
                "error": b["error"],
                "avg_duration_ms": round(b["dur_sum"] / b["total"], 2) if b["total"] else 0.0,
            }
            for label, b in buckets.items()
        ]

        return {
            "total_traces": int(total_traces or 0),
            "successful_traces": int(ok_traces or 0),
            "failed_traces": int(err_traces or 0),
            "avg_latency_ms": round(float(avg_latency or 0.0), 2),
            "p95_latency_ms": round(p95, 2),
            "total_replays": total_replays,
            "slowest_operations": slowest_operations,
            "recent_traces": recent,
            "service_health": service_health,
            "trace_volume": trace_volume,
        }
