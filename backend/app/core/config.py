from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULT_SECRETS = {
    "dev-only-insecure-secret-change-in-production-32chars",
    "changeme",
    "secret",
    "",
}

INSECURE_DEFAULT_PASSWORDS = {
    "timecapsule-admin-dev",
    "admin",
    "password",
    "changeme",
    "",
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="TIMECAPSULE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["development", "test", "production"] = "development"
    app_name: str = "TimeCapsule"
    debug: bool = False

    database_url: str = "sqlite:///./timecapsule.db"
    db_pool_size: int = 3
    db_max_overflow: int = 2
    db_pool_recycle_seconds: int = 300
    db_pool_timeout_seconds: int = 15
    db_connect_timeout_seconds: int = 10

    secret_key: str = "dev-only-insecure-secret-change-in-production-32chars"
    admin_email: str = "admin@timecapsule.local"
    admin_password: str = "timecapsule-admin-dev"
    session_ttl_seconds: int = 86400
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    max_payload_bytes: int = 262144
    rate_limit_login_per_min: int = 20
    rate_limit_ingest_per_min: int = 600
    retention_days: int = 30

    embedded_worker: bool = False
    embedded_worker_shutdown_timeout_seconds: float = 10.0
    worker_id: str = "worker-1"
    worker_poll_interval_seconds: float = 1.0
    worker_lease_seconds: int = 60
    worker_max_attempts: int = 3
    replay_max_injected_delay_ms: int = 10000

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        cleaned = value.strip()
        # Render, Neon, and PaaS providers often emit postgres:// or postgresql:// URLs;
        # rewrite the scheme while preserving all SSL and pooling query parameters.
        if cleaned.startswith("postgres://"):
            return "postgresql+psycopg2://" + cleaned[len("postgres://") :]
        if cleaned.startswith("postgresql://") and "+" not in cleaned.split("://", 1)[0]:
            return "postgresql+psycopg2://" + cleaned[len("postgresql://") :]
        return cleaned

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()
        ]

    def validate_production_secrets(self) -> None:
        """Fail fast in production when insecure defaults, missing secrets, or SQLite are set."""
        if self.env != "production":
            return
        if self.database_url.startswith("sqlite"):
            raise RuntimeError(
                "Production mode requires PostgreSQL TIMECAPSULE_DATABASE_URL; "
                "SQLite fallback is disabled."
            )
        if self.secret_key in INSECURE_DEFAULT_SECRETS or len(self.secret_key) < 32:
            raise RuntimeError(
                "TIMECAPSULE_SECRET_KEY must be a strong random value (>=32 chars) in production."
            )
        if self.admin_password in INSECURE_DEFAULT_PASSWORDS or len(self.admin_password) < 12:
            raise RuntimeError(
                "TIMECAPSULE_ADMIN_PASSWORD must be a strong password (>=12 chars) in production."
            )
        if not self.cookie_secure:
            raise RuntimeError("TIMECAPSULE_COOKIE_SECURE must be true in production.")


@lru_cache
def _cached_settings() -> Settings:
    return Settings()


def get_settings() -> Settings:
    # Allow explicit override in tests when env vars are mutated after import
    if os.environ.get("TIMECAPSULE_SKIP_CACHE") == "1":
        return Settings()
    return _cached_settings()
