from __future__ import annotations

import asyncio
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.config import Settings
from app.core.database import Base, get_engine, get_session_factory, reset_engine
from app.core.rate_limit import rate_limiter
from app.main import create_app, lifespan
from app.models.entities import ReplayJob
from app.repositories.project_repo import ProjectRepository
from app.repositories.trace_repo import TraceRepository
from app.schemas.dto import TraceIngestRequest
from fastapi.testclient import TestClient


def _ingest_sample_trace(db_url: str) -> str:
    reset_engine(db_url)
    Base.metadata.create_all(bind=get_engine())
    sf = get_session_factory()
    now = datetime.now(UTC)

    with sf() as db:
        proj = ProjectRepository(db).create_project("EmbeddedProj")
        trace_obj, _ = TraceRepository(db).ingest_trace(
            proj.id,
            TraceIngestRequest.model_validate(
                {
                    "trace_id": "e" * 32,
                    "root_span_id": "f" * 16,
                    "service_name": "checkout-service",
                    "environment": "production",
                    "request_method": "POST",
                    "request_path": "/orders/checkout",
                    "request_status": 200,
                    "started_at": now.isoformat(),
                    "finished_at": (now + timedelta(milliseconds=15)).isoformat(),
                    "duration_ms": 15.0,
                    "status": "ok",
                    "sanitized_request_snapshot": {
                        "method": "POST",
                        "path": "/orders/checkout",
                        "headers": {"content-type": "application/json"},
                        "body": {
                            "captured": True,
                            "json": {
                                "order_id": "ORD-EMB-1",
                                "customer_id": "CUST-1",
                                "items": [{"sku": "SKU-ENT-500", "quantity": 1}],
                                "scenario": "healthy",
                            },
                        },
                    },
                    "sanitized_response_snapshot": {
                        "status_code": 200,
                        "body": {
                            "captured": True,
                            "json": {
                                "order_id": "ORD-EMB-1",
                                "customer_id": "CUST-1",
                                "status": "success",
                                "warehouse": "us-east-1",
                                "subtotal": 1200.0,
                                "discount": 0.0,
                                "total": 1200.0,
                                "currency": "USD",
                                "inventory_attempts": 1,
                                "scenario": "healthy",
                            },
                        },
                    },
                    "spans": [
                        {
                            "span_id": "f" * 16,
                            "parent_span_id": None,
                            "name": "POST /orders/checkout",
                            "kind": "server",
                            "status": "ok",
                            "started_at": now.isoformat(),
                            "finished_at": (now + timedelta(milliseconds=15)).isoformat(),
                            "duration_ms": 15.0,
                        },
                        {
                            "span_id": "1" * 16,
                            "parent_span_id": "f" * 16,
                            "name": "HTTP POST inventory.internal/v1/inventory/check",
                            "kind": "client",
                            "status": "ok",
                            "started_at": (now + timedelta(milliseconds=2)).isoformat(),
                            "finished_at": (now + timedelta(milliseconds=7)).isoformat(),
                            "duration_ms": 5.0,
                            "request_snapshot": {
                                "method": "POST",
                                "url": "http://inventory.internal/v1/inventory/check",
                                "body": {
                                    "captured": True,
                                    "json": {
                                        "order_id": "ORD-EMB-1",
                                        "items": [{"sku": "SKU-ENT-500", "quantity": 1}],
                                    },
                                },
                            },
                            "response_snapshot": {
                                "status_code": 200,
                                "headers": {"content-type": "application/json"},
                                "body": {
                                    "captured": True,
                                    "json": {"available": True, "warehouse": "us-east-1"},
                                },
                            },
                        },
                        {
                            "span_id": "2" * 16,
                            "parent_span_id": "f" * 16,
                            "name": "HTTP POST pricing.internal/v1/pricing/calculate",
                            "kind": "client",
                            "status": "ok",
                            "started_at": (now + timedelta(milliseconds=8)).isoformat(),
                            "finished_at": (now + timedelta(milliseconds=13)).isoformat(),
                            "duration_ms": 5.0,
                            "request_snapshot": {
                                "method": "POST",
                                "url": "http://pricing.internal/v1/pricing/calculate",
                                "body": {
                                    "captured": True,
                                    "json": {
                                        "order_id": "ORD-EMB-1",
                                        "items": [{"sku": "SKU-ENT-500", "quantity": 1}],
                                        "promo_code": None,
                                    },
                                },
                            },
                            "response_snapshot": {
                                "status_code": 200,
                                "headers": {"content-type": "application/json"},
                                "body": {
                                    "captured": True,
                                    "json": {
                                        "currency": "USD",
                                        "subtotal": 1200.0,
                                        "discount": 0.0,
                                        "total": 1200.0,
                                    },
                                },
                            },
                        },
                    ],
                }
            ),
        )
        return trace_obj.id


def test_embedded_worker_disabled_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_url = f"sqlite:///{tmp_path / 'disabled.db'}"
    monkeypatch.setenv("TIMECAPSULE_DATABASE_URL", db_url)
    monkeypatch.setenv("TIMECAPSULE_EMBEDDED_WORKER", "false")
    reset_engine(db_url)
    Base.metadata.create_all(bind=get_engine())

    app = create_app()
    with TestClient(app):
        assert app.state.embedded_worker_task is None
        assert app.state.embedded_worker_stop is None


def test_embedded_worker_startup_replay_completion_and_restart_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_url = f"sqlite:///{tmp_path / 'embedded.db'}"
    monkeypatch.setenv("TIMECAPSULE_DATABASE_URL", db_url)
    monkeypatch.setenv("TIMECAPSULE_EMBEDDED_WORKER", "true")
    monkeypatch.setenv("TIMECAPSULE_WORKER_POLL_INTERVAL_SECONDS", "0.1")
    monkeypatch.setenv("TIMECAPSULE_ADMIN_EMAIL", "admin@timecapsule.test")
    monkeypatch.setenv("TIMECAPSULE_ADMIN_PASSWORD", "test-admin-password-123")
    monkeypatch.setenv("TIMECAPSULE_SECRET_KEY", "test-secret-key-at-least-32-chars-long")
    rate_limiter.reset()

    trace_record_id = _ingest_sample_trace(db_url)

    # Seed an interrupted job whose lease expired before API wake-up (simulating Render cold start)
    sf = get_session_factory()
    with sf() as db:
        stale_job = ReplayJob(
            trace_id=trace_record_id,
            status="running",
            worker_id="embedded-previous-instance",
            attempts=1,
            max_attempts=3,
            lease_expires_at=datetime.now(UTC) - timedelta(minutes=2),
            fault_configuration={"profile": "http_500", "target_app": "checkout-service"},
        )
        db.add(stale_job)
        db.commit()
        stale_job_id = stale_job.id

    app = create_app()
    with TestClient(app) as client:
        assert app.state.embedded_worker_task is not None
        assert not app.state.embedded_worker_task.done()
        assert str(app.state.embedded_worker_id).startswith("embedded-")

        login = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@timecapsule.test", "password": "test-admin-password-123"},
        )
        assert login.status_code == 200
        csrf = login.json()["csrf_token"]

        # Submit a new replay job via API; embedded worker must claim and complete it
        created = client.post(
            f"/api/v1/traces/{trace_record_id}/replays",
            json={"target_app": "checkout-service", "fault_configuration": {"profile": "normal"}},
            headers={"X-CSRF-Token": csrf},
        )
        assert created.status_code == 202
        new_job_id = created.json()["id"]

        deadline = time.monotonic() + 10.0
        new_job_data = None
        stale_job_data = None
        while time.monotonic() < deadline:
            r1 = client.get(f"/api/v1/replays/{new_job_id}").json()
            r2 = client.get(f"/api/v1/replays/{stale_job_id}").json()
            if r1["status"] == "completed" and r2["status"] == "completed":
                new_job_data = r1
                stale_job_data = r2
                break
            time.sleep(0.1)

        assert new_job_data is not None
        assert new_job_data["result"]["response_match"] is True
        assert new_job_data["worker_id"] == app.state.embedded_worker_id

        assert stale_job_data is not None
        assert stale_job_data["result"]["replayed_status"] == 500
        assert stale_job_data["worker_id"] == app.state.embedded_worker_id

    # After lifespan shutdown, embedded worker task must be cleaned up
    assert app.state.embedded_worker_task is None
    assert app.state.embedded_worker_stop is None


@pytest.mark.asyncio
async def test_embedded_worker_graceful_and_timeout_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_url = f"sqlite:///{tmp_path / 'cancel.db'}"
    monkeypatch.setenv("TIMECAPSULE_DATABASE_URL", db_url)
    monkeypatch.setenv("TIMECAPSULE_EMBEDDED_WORKER", "true")
    monkeypatch.setenv("TIMECAPSULE_EMBEDDED_WORKER_SHUTDOWN_TIMEOUT_SECONDS", "0.05")
    reset_engine(db_url)
    Base.metadata.create_all(bind=get_engine())

    import app.main as app_main

    cancelled_seen = False

    async def _slow_worker(stop_event: asyncio.Event, **_kwargs: object) -> None:
        nonlocal cancelled_seen
        try:
            await stop_event.wait()
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            cancelled_seen = True
            raise

    monkeypatch.setattr(app_main, "run_worker_loop", _slow_worker)
    test_app = create_app()

    async with lifespan(test_app):
        assert test_app.state.embedded_worker_task is not None

    assert cancelled_seen is True
    assert test_app.state.embedded_worker_task is None


def test_api_startup_with_production_settings_and_embedded_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Verify Settings validation passes with production Render + Neon settings
    prod = Settings(
        env="production",
        database_url="postgresql+psycopg2://user:pass@ep-demo.us-east-2.aws.neon.tech/neondb?sslmode=require",
        secret_key="prod-secret-key-at-least-32-chars-long",
        admin_email="admin@timecapsule.prod",
        admin_password="strong-prod-password-123",
        cookie_secure=True,
        cookie_samesite="none",
        cors_origins="https://timecapsule-web.onrender.com",
        embedded_worker=True,
    )
    prod.validate_production_secrets()

    # Simulate lifespan startup using production-validated flags against SQLite for test isolation
    monkeypatch.setenv("TIMECAPSULE_ENV", "test")
    monkeypatch.setenv("TIMECAPSULE_EMBEDDED_WORKER", "true")
    db_url = f"sqlite:///{tmp_path / 'prod_sim.db'}"
    monkeypatch.setenv("TIMECAPSULE_DATABASE_URL", db_url)
    reset_engine(db_url)
    Base.metadata.create_all(bind=get_engine())

    os.environ["TIMECAPSULE_SKIP_CACHE"] = "1"
    app = create_app()
    with TestClient(app) as client:
        res = client.get("/api/v1/health")
        assert res.status_code == 200
        assert res.json()["database"] == "connected"
