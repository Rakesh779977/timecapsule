from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.database import get_db
from app.repositories.project_repo import ProjectRepository
from app.repositories.trace_repo import TraceRepository
from app.schemas.dto import (
    APIKeyCreateRequest,
    APIKeyCreateResponse,
    APIKeyRead,
    ProjectCreateRequest,
    ProjectRead,
    ProjectUpdateRequest,
    ServiceRead,
)

router = APIRouter(tags=["projects"])


@router.get("/projects", response_model=list[ProjectRead])
def list_projects(
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> list[ProjectRead]:
    projects = ProjectRepository(db).list_projects()
    return [ProjectRead.model_validate(p) for p in projects]


@router.post("/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> ProjectRead:
    repo = ProjectRepository(db)
    if repo.get_project_by_name(payload.name.strip()) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A project with this name already exists.",
        )
    project = repo.create_project(
        name=payload.name,
        description=payload.description,
        retention_days=payload.retention_days,
        capture_config=payload.capture_config,
    )
    return ProjectRead.model_validate(project)


@router.patch("/projects/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> ProjectRead:
    repo = ProjectRepository(db)
    project = repo.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    updated = repo.update_project(
        project,
        name=payload.name,
        description=payload.description,
        retention_days=payload.retention_days,
        capture_config=payload.capture_config,
    )
    return ProjectRead.model_validate(updated)


@router.get("/projects/{project_id}/api-keys", response_model=list[APIKeyRead])
def list_api_keys(
    project_id: str,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> list[APIKeyRead]:
    repo = ProjectRepository(db)
    if repo.get_project(project_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    keys = repo.list_api_keys(project_id)
    return [APIKeyRead.model_validate(k) for k in keys]


@router.post(
    "/projects/{project_id}/api-keys",
    response_model=APIKeyCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_api_key(
    project_id: str,
    payload: APIKeyCreateRequest,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> APIKeyCreateResponse:
    repo = ProjectRepository(db)
    if repo.get_project(project_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    api_key, raw_key = repo.create_api_key(project_id, payload.name)
    return APIKeyCreateResponse(
        id=api_key.id,
        project_id=api_key.project_id,
        key_prefix=api_key.key_prefix,
        name=api_key.name,
        created_at=api_key.created_at,
        last_used_at=api_key.last_used_at,
        revoked_at=api_key.revoked_at,
        raw_key=raw_key,
    )


@router.delete("/projects/{project_id}/api-keys/{key_id}", response_model=APIKeyRead)
def revoke_api_key(
    project_id: str,
    key_id: str,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> APIKeyRead:
    repo = ProjectRepository(db)
    api_key = repo.revoke_api_key(project_id, key_id)
    if api_key is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found.")
    return APIKeyRead.model_validate(api_key)


@router.post("/projects/{project_id}/retention/purge")
def purge_expired_traces(
    project_id: str,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> dict[str, int]:
    proj_repo = ProjectRepository(db)
    project = proj_repo.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    deleted = TraceRepository(db).purge_expired_traces(project.id, project.retention_days)
    return {"deleted_traces": deleted}


@router.get("/services", response_model=list[ServiceRead])
def list_services(
    project_id: str | None = None,
    db: Session = Depends(get_db),
    _admin: dict[str, str] = Depends(get_current_admin),
) -> list[ServiceRead]:
    rows = ProjectRepository(db).list_services_with_stats(project_id=project_id)
    return [ServiceRead(**row) for row in rows]
