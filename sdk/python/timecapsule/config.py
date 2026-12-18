from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_list(name: str) -> list[str]:
    raw = os.environ.get(name)
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class TimeCapsuleConfig:
    """Configuration for the TimeCapsule Python SDK."""

    service_name: str = field(
        default_factory=lambda: os.environ.get("TIMECAPSULE_SERVICE_NAME", "python-service")
    )
    environment: str = field(
        default_factory=lambda: os.environ.get("TIMECAPSULE_ENVIRONMENT", "development")
    )
    api_url: str = field(
        default_factory=lambda: os.environ.get("TIMECAPSULE_API_URL", "http://localhost:8000")
    )
    api_key: str = field(default_factory=lambda: os.environ.get("TIMECAPSULE_API_KEY", ""))
    sdk_version: str = "0.1.0"
    enabled: bool = field(default_factory=lambda: _env_bool("TIMECAPSULE_ENABLED", True))
    capture_request_body: bool = field(
        default_factory=lambda: _env_bool("TIMECAPSULE_CAPTURE_REQUEST_BODY", False)
    )
    capture_response_body: bool = field(
        default_factory=lambda: _env_bool("TIMECAPSULE_CAPTURE_RESPONSE_BODY", False)
    )
    max_payload_bytes: int = field(
        default_factory=lambda: _env_int("TIMECAPSULE_MAX_PAYLOAD_BYTES", 65536)
    )
    redacted_fields: list[str] = field(
        default_factory=lambda: _env_list("TIMECAPSULE_REDACTED_FIELDS")
    )
    redacted_headers: list[str] = field(
        default_factory=lambda: _env_list("TIMECAPSULE_REDACTED_HEADERS")
    )
    queue_size: int = field(default_factory=lambda: _env_int("TIMECAPSULE_QUEUE_SIZE", 500))
    export_timeout_seconds: float = 5.0
    max_retries: int = 3
    excluded_paths: list[str] = field(
        default_factory=lambda: ["/health", "/metrics", "/favicon.ico"]
    )
    propagate_traceparent: bool = True
