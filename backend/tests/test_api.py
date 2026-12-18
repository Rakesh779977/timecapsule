from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from app.core.config import Settings
from fastapi.testclient import TestClient


def test_production_secret_and_database_validation() -> None:
    from app.core.database import _build_engine

    bad_settings = Settings(
        env="production",
        database_url="postgresql+psycopg2://user:pass@ep-cool.us-east-2.aws.neon.tech/neondb?sslmode=require",
        secret_key="short",
        admin_password="timecapsule-admin-dev",
        cookie_secure=False,
    )
    with pytest.raises(RuntimeError):
        bad_settings.validate_production_secrets()

    # Production must never silently fall back to SQLite
    sqlite_prod = Settings(
        env="production",
        database_url="sqlite:///./timecapsule.db",
        secret_key="x" * 40,
        admin_password="strong-prod-password-123",
        cookie_secure=True,
    )
    with pytest.raises(RuntimeError, match="SQLite"):
        sqlite_prod.validate_production_secrets()

    # Neon pooled postgres:// URL normalization preserves SSL & channel_binding query params
    neon_settings = Settings(
        env="production",
        database_url="postgres://neondb_owner:pw@ep-test-pooler.c-2.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
        secret_key="x" * 40,
        admin_password="strong-prod-password-123",
        cookie_secure=True,
        cookie_samesite="none",
        cors_origins="https://timecapsule-web.onrender.com/ , https://custom.example.com",
        embedded_worker=True,
    )
    neon_settings.validate_production_secrets()
    assert neon_settings.database_url.startswith("postgresql+psycopg2://")
    assert "sslmode=require" in neon_settings.database_url
    assert "channel_binding=require" in neon_settings.database_url
    assert neon_settings.cors_origin_list == [
        "https://timecapsule-web.onrender.com",
        "https://custom.example.com",
    ]

    pg_engine = _build_engine(neon_settings.database_url, settings=neon_settings)
    assert pg_engine.pool.size() == neon_settings.db_pool_size
    assert pg_engine.pool._max_overflow == neon_settings.db_max_overflow
    assert pg_engine.pool._pre_ping is True
    assert pg_engine.pool._recycle == neon_settings.db_pool_recycle_seconds
    pg_engine.dispose()


def test_health_and_auth_csrf_flow(client: TestClient) -> None:
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # Unauthenticated access rejected
    assert client.get("/api/v1/projects").status_code == 401

    # Bad password rejected
    bad = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@timecapsule.test", "password": "wrong"},
    )
    assert bad.status_code == 401

    # Valid login sets HttpOnly cookie & CSRF
    ok = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@timecapsule.test", "password": "test-admin-password-123"},
    )
    assert ok.status_code == 200
    csrf = ok.json()["csrf_token"]
    assert "timecapsule_session" in client.cookies

    # State-changing request without CSRF fails
    no_csrf = client.post("/api/v1/projects", json={"name": "Alpha"})
    assert no_csrf.status_code == 403

    # State-changing request with CSRF succeeds
    with_csrf = client.post(
        "/api/v1/projects",
        json={"name": "Alpha", "description": "Primary"},
        headers={"X-CSRF-Token": csrf},
    )
    assert with_csrf.status_code == 201


def test_project_api_keys_ingest_pagination_and_redaction(
    authed_client: tuple[TestClient, dict[str, str]],
) -> None:
    client, headers = authed_client

    proj = client.post(
        "/api/v1/projects",
        json={"name": "Payments", "retention_days": 14},
        headers=headers,
    )
    assert proj.status_code == 201
    project_id = proj.json()["id"]

    # Create API key and verify raw key is never returned on subsequent list
    key_resp = client.post(
        f"/api/v1/projects/{project_id}/api-keys",
        json={"name": "prod-key"},
        headers=headers,
    )
    assert key_resp.status_code == 201
    raw_key = key_resp.json()["raw_key"]
    key_id = key_resp.json()["id"]
    assert raw_key.startswith("tc_live_")

    listed_keys = client.get(f"/api/v1/projects/{project_id}/api-keys")
    assert listed_keys.status_code == 200
    assert "raw_key" not in listed_keys.json()[0]

    # Ingest 3 traces (2 ok, 1 error) with sensitive fields to verify server-side redaction
    now = datetime.now(UTC)
    for i in range(3):
        is_err = i == 2
        trace_payload = {
            "trace_id": f"{i:032x}",
            "root_span_id": f"{i + 1:016x}",
            "service_name": "billing-api",
            "environment": "staging",
            "sdk_version": "0.1.0",
            "request_method": "POST",
            "request_path": f"/v1/charge/{i}",
            "request_status": 502 if is_err else 200,
            "started_at": (now + timedelta(seconds=i)).isoformat(),
            "finished_at": (now + timedelta(seconds=i, milliseconds=45)).isoformat(),
            "duration_ms": 45.0 + i * 10,
            "status": "error" if is_err else "ok",
            "sanitized_request_snapshot": {
                "headers": {
                    "authorization": "Bearer super-secret",
                    "content-type": "application/json",
                },
                "body": {"json": {"amount": 100, "password": "plain-password"}},
            },
            "sanitized_response_snapshot": {
                "status_code": 502 if is_err else 200,
                "body": {"json": {"ok": not is_err}},
            },
            "spans": [
                {
                    "span_id": f"{i + 1:016x}",
                    "parent_span_id": None,
                    "name": f"POST /v1/charge/{i}",
                    "kind": "server",
                    "status": "error" if is_err else "ok",
                    "started_at": (now + timedelta(seconds=i)).isoformat(),
                    "finished_at": (now + timedelta(seconds=i, milliseconds=45)).isoformat(),
                    "duration_ms": 45.0 + i * 10,
                },
                {
                    "span_id": f"{i + 100:016x}",
                    "parent_span_id": f"{i + 1:016x}",
                    "name": "HTTP POST stripe.internal/charges",
                    "kind": "client",
                    "status": "error" if is_err else "ok",
                    "started_at": (now + timedelta(seconds=i, milliseconds=5)).isoformat(),
                    "finished_at": (now + timedelta(seconds=i, milliseconds=35)).isoformat(),
                    "duration_ms": 30.0,
                },
            ],
        }
        ingest = client.post(
            "/api/v1/ingest/traces",
            json=trace_payload,
            headers={"X-API-Key": raw_key},
        )
        assert ingest.status_code == 202

    # Pagination & filtering
    page1 = client.get("/api/v1/traces?page=1&page_size=2")
    assert page1.status_code == 200
    assert page1.json()["total"] == 3
    assert len(page1.json()["items"]) == 2
    assert page1.json()["total_pages"] == 2

    err_only = client.get("/api/v1/traces?status=error")
    assert err_only.status_code == 200
    assert err_only.json()["total"] == 1
    err_trace_id = err_only.json()["items"][0]["id"]

    # Detail + hierarchy + redaction verification
    detail = client.get(f"/api/v1/traces/{err_trace_id}")
    assert detail.status_code == 200
    detail_json = detail.json()
    assert len(detail_json["spans"]) == 2
    assert detail_json["spans"][1]["parent_span_id"] == detail_json["root_span_id"]
    assert detail_json["sanitized_request_snapshot"]["headers"]["authorization"] == "[REDACTED]"
    assert detail_json["sanitized_request_snapshot"]["body"]["json"]["password"] == "[REDACTED]"

    # Dashboard metrics
    metrics = client.get("/api/v1/dashboard/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["total_traces"] == 3
    assert metrics.json()["failed_traces"] == 1
    assert metrics.json()["successful_traces"] == 2

    # Revoke key blocks further ingestion
    rev = client.delete(f"/api/v1/projects/{project_id}/api-keys/{key_id}", headers=headers)
    assert rev.status_code == 200
    blocked = client.post(
        "/api/v1/ingest/traces",
        json=trace_payload,
        headers={"X-API-Key": raw_key},
    )
    assert blocked.status_code == 401
