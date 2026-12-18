from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class HealthResponse(BaseModel):
    status: str
    database: str
    env: str
    version: str = "0.1.0"


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)


class LoginResponse(BaseModel):
    email: str
    csrf_token: str


class SessionRead(BaseModel):
    authenticated: bool
    email: str | None = None
    csrf_token: str | None = None


class ProjectCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    retention_days: int = Field(default=30, ge=1, le=3650)
    capture_config: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    capture_config: dict[str, Any] | None = None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    capture_config: dict[str, Any]
    retention_days: int
    created_at: datetime


class APIKeyCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)


class APIKeyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    key_prefix: str
    name: str
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class APIKeyCreateResponse(APIKeyRead):
    raw_key: str


class ServiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    name: str
    environment: str
    sdk_version: str
    last_seen_at: datetime
    trace_count: int = 0
    error_count: int = 0
    avg_duration_ms: float = 0.0


class SpanIngest(BaseModel):
    span_id: str = Field(..., min_length=8, max_length=32)
    parent_span_id: str | None = Field(default=None, max_length=32)
    name: str = Field(..., min_length=1, max_length=255)
    kind: Literal["server", "client", "internal"] = "internal"
    status: Literal["ok", "error"] = "ok"
    started_at: datetime
    finished_at: datetime
    duration_ms: float = Field(..., ge=0.0)
    attributes: dict[str, Any] = Field(default_factory=dict)
    request_snapshot: dict[str, Any] | None = None
    response_snapshot: dict[str, Any] | None = None
    error_details: dict[str, Any] | None = None


class TraceIngestRequest(BaseModel):
    trace_id: str = Field(..., min_length=16, max_length=64)
    root_span_id: str = Field(..., min_length=8, max_length=32)
    service_name: str = Field(..., min_length=1, max_length=120)
    environment: str = Field(default="development", min_length=1, max_length=64)
    sdk_version: str = Field(default="0.1.0", min_length=1, max_length=32)
    request_method: str = Field(..., min_length=1, max_length=16)
    request_path: str = Field(..., min_length=1, max_length=512)
    request_status: int = Field(..., ge=100, le=599)
    started_at: datetime
    finished_at: datetime
    duration_ms: float = Field(..., ge=0.0)
    status: Literal["ok", "error"] = "ok"
    sanitized_request_snapshot: dict[str, Any] = Field(default_factory=dict)
    sanitized_response_snapshot: dict[str, Any] = Field(default_factory=dict)
    spans: list[SpanIngest] = Field(default_factory=list, max_length=500)


class TraceIngestResponse(BaseModel):
    id: str
    trace_id: str
    service_id: str
    span_count: int


class SpanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime
    duration_ms: float
    attributes: dict[str, Any]
    request_snapshot: dict[str, Any] | None
    response_snapshot: dict[str, Any] | None
    error_details: dict[str, Any] | None


class TraceListItem(BaseModel):
    id: str
    project_id: str
    service_id: str
    service_name: str
    environment: str
    trace_id: str
    root_span_id: str
    request_method: str
    request_path: str
    request_status: int
    started_at: datetime
    finished_at: datetime
    duration_ms: float
    status: str
    span_count: int
    replay_count: int


class TraceListResponse(BaseModel):
    items: list[TraceListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class TraceDetailRead(BaseModel):
    id: str
    project_id: str
    service_id: str
    service_name: str
    environment: str
    trace_id: str
    root_span_id: str
    request_method: str
    request_path: str
    request_status: int
    started_at: datetime
    finished_at: datetime
    duration_ms: float
    status: str
    sanitized_request_snapshot: dict[str, Any]
    sanitized_response_snapshot: dict[str, Any]
    spans: list[SpanRead]
    replay_jobs: list[ReplayJobRead] = Field(default_factory=list)


class FaultConfiguration(BaseModel):
    profile: Literal[
        "normal",
        "http_500",
        "connection_error",
        "timeout",
        "injected_latency",
        "custom_status",
        "selected_dependency_failure",
    ] = "normal"
    target_url_contains: str | None = Field(default=None, max_length=255)
    target_span_index: int | None = Field(default=None, ge=0, le=500)
    custom_status_code: int | None = Field(default=None, ge=100, le=599)
    custom_response_body: dict[str, Any] | str | None = None
    delay_ms: int = Field(default=0, ge=0, le=10000)
    failure_mode: Literal["http_status", "connection_error", "timeout"] = "http_status"
    ignored_json_paths: list[str] = Field(default_factory=list)

    @field_validator("ignored_json_paths")
    @classmethod
    def clean_ignored_paths(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v and v.strip()]


class ReplayJobCreateRequest(BaseModel):
    target_app: str = Field(default="checkout-service", min_length=1, max_length=120)
    fault_configuration: FaultConfiguration = Field(default_factory=FaultConfiguration)


class DependencyMatchDetail(BaseModel):
    call_index: int
    method: str
    url: str
    matched: bool
    fixture_span_id: str | None = None
    match_strategy: str
    fault_applied: str | None = None
    status_code: int | None = None
    error: str | None = None
    duration_ms: float = 0.0


class ReplayResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    replay_job_id: str
    original_status: int
    replayed_status: int
    original_response: dict[str, Any]
    replayed_response: dict[str, Any]
    response_match: bool
    differences: list[dict[str, Any]]
    dependency_matches: list[dict[str, Any]]
    execution_metadata: dict[str, Any]
    created_at: datetime


class ReplayJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    trace_id: str
    status: str
    fault_configuration: dict[str, Any]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    worker_id: str | None
    attempts: int
    max_attempts: int
    lease_expires_at: datetime | None
    last_heartbeat_at: datetime | None
    error_message: str | None
    result: ReplayResultRead | None = None


class TraceVolumePoint(BaseModel):
    bucket: str
    total: int
    ok: int
    error: int
    avg_duration_ms: float


class ServiceHealthSummary(BaseModel):
    service_id: str
    service_name: str
    environment: str
    sdk_version: str
    last_seen_at: datetime
    total_traces: int
    error_traces: int
    avg_duration_ms: float
    health: Literal["healthy", "degraded", "failing"]


class DashboardMetricsResponse(BaseModel):
    total_traces: int
    successful_traces: int
    failed_traces: int
    avg_latency_ms: float
    p95_latency_ms: float
    total_replays: int
    slowest_operations: list[dict[str, Any]]
    recent_traces: list[TraceListItem]
    service_health: list[ServiceHealthSummary]
    trace_volume: list[TraceVolumePoint]
