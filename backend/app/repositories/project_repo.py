from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import generate_api_key, hash_api_key
from app.models.entities import APIKey, Project, Service, Trace


def utcnow() -> datetime:
    return datetime.now(UTC)


class ProjectRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_projects(self) -> list[Project]:
        return list(self.db.scalars(select(Project).order_by(Project.created_at.asc())).all())

    def get_project(self, project_id: str) -> Project | None:
        return self.db.get(Project, project_id)

    def get_project_by_name(self, name: str) -> Project | None:
        return self.db.scalar(select(Project).where(Project.name == name))

    def create_project(
        self,
        name: str,
        description: str | None = None,
        retention_days: int = 30,
        capture_config: dict[str, Any] | None = None,
    ) -> Project:
        default_config: dict[str, Any] = {
            "capture_request_body": True,
            "capture_response_body": True,
            "max_payload_bytes": 262144,
            "redacted_fields": ["password", "token", "secret", "api_key", "card_number", "cvv"],
        }
        if capture_config:
            default_config.update(capture_config)

        project = Project(
            name=name.strip(),
            description=description,
            retention_days=retention_days,
            capture_config=default_config,
        )
        self.db.add(project)
        self.db.commit()
        self.db.refresh(project)
        return project

    def update_project(
        self,
        project: Project,
        *,
        name: str | None = None,
        description: str | None = None,
        retention_days: int | None = None,
        capture_config: dict[str, Any] | None = None,
    ) -> Project:
        if name is not None:
            project.name = name.strip()
        if description is not None:
            project.description = description
        if retention_days is not None:
            project.retention_days = retention_days
        if capture_config is not None:
            merged = dict(project.capture_config or {})
            merged.update(capture_config)
            project.capture_config = merged
        self.db.commit()
        self.db.refresh(project)
        return project

    def list_api_keys(self, project_id: str) -> list[APIKey]:
        return list(
            self.db.scalars(
                select(APIKey)
                .where(APIKey.project_id == project_id)
                .order_by(APIKey.created_at.desc())
            ).all()
        )

    def create_api_key(self, project_id: str, name: str) -> tuple[APIKey, str]:
        raw_key, key_hash, key_prefix = generate_api_key()
        api_key = APIKey(
            project_id=project_id,
            key_hash=key_hash,
            key_prefix=key_prefix,
            name=name.strip(),
        )
        self.db.add(api_key)
        self.db.commit()
        self.db.refresh(api_key)
        return api_key, raw_key

    def revoke_api_key(self, project_id: str, key_id: str) -> APIKey | None:
        api_key = self.db.scalar(
            select(APIKey).where(APIKey.id == key_id, APIKey.project_id == project_id)
        )
        if api_key is None:
            return None
        if api_key.revoked_at is None:
            api_key.revoked_at = utcnow()
            self.db.commit()
            self.db.refresh(api_key)
        return api_key

    def authenticate_api_key(self, raw_key: str) -> APIKey | None:
        if not raw_key:
            return None
        key_hash = hash_api_key(raw_key.strip())
        api_key = self.db.scalar(
            select(APIKey).where(APIKey.key_hash == key_hash, APIKey.revoked_at.is_(None))
        )
        if api_key is not None:
            api_key.last_used_at = utcnow()
            self.db.commit()
        return api_key

    def upsert_service(
        self,
        project_id: str,
        name: str,
        environment: str,
        sdk_version: str,
    ) -> Service:
        service = self.db.scalar(
            select(Service).where(
                Service.project_id == project_id,
                Service.name == name,
                Service.environment == environment,
            )
        )
        now = utcnow()
        if service is None:
            service = Service(
                project_id=project_id,
                name=name,
                environment=environment,
                sdk_version=sdk_version,
                last_seen_at=now,
            )
            self.db.add(service)
            self.db.flush()
        else:
            service.sdk_version = sdk_version
            service.last_seen_at = now
        return service

    def list_services_with_stats(self, project_id: str | None = None) -> list[dict[str, Any]]:
        stmt = select(Service).order_by(Service.last_seen_at.desc())
        if project_id:
            stmt = stmt.where(Service.project_id == project_id)
        services = list(self.db.scalars(stmt).all())

        results: list[dict[str, Any]] = []
        for svc in services:
            total, err_count, avg_dur = self.db.execute(
                select(
                    func.count(Trace.id),
                    func.count(Trace.id).filter(Trace.status == "error"),
                    func.coalesce(func.avg(Trace.duration_ms), 0.0),
                ).where(Trace.service_id == svc.id)
            ).one()
            results.append(
                {
                    "id": svc.id,
                    "project_id": svc.project_id,
                    "name": svc.name,
                    "environment": svc.environment,
                    "sdk_version": svc.sdk_version,
                    "last_seen_at": svc.last_seen_at,
                    "trace_count": int(total or 0),
                    "error_count": int(err_count or 0),
                    "avg_duration_ms": round(float(avg_dur or 0.0), 2),
                }
            )
        return results
