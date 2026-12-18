from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.core.database import Base, get_engine, get_session_factory, reset_engine
from app.models.entities import ReplayJob
from app.repositories.project_repo import ProjectRepository
from app.repositories.replay_repo import ReplayRepository
from app.repositories.trace_repo import TraceRepository
from app.schemas.dto import TraceIngestRequest

from worker.replay_worker import process_one_job


@pytest.mark.asyncio
async def test_worker_concurrent_claiming_lease_recovery_and_execution(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'worker_test.db'}"
    reset_engine(db_url)
    Base.metadata.create_all(bind=get_engine())
    sf = get_session_factory()

    now = datetime.now(UTC)
    with sf() as db:
        proj = ProjectRepository(db).create_project("WorkerProj")
        trace_obj, _ = TraceRepository(db).ingest_trace(
            proj.id,
            TraceIngestRequest.model_validate(
                {
                    "trace_id": "a" * 32,
                    "root_span_id": "b" * 16,
                    "service_name": "checkout-service",
                    "environment": "test",
                    "request_method": "POST",
                    "request_path": "/orders/checkout",
                    "request_status": 200,
                    "started_at": now.isoformat(),
                    "finished_at": (now + timedelta(milliseconds=20)).isoformat(),
                    "duration_ms": 20.0,
                    "status": "ok",
                    "sanitized_request_snapshot": {
                        "method": "POST",
                        "path": "/orders/checkout",
                        "headers": {"content-type": "application/json"},
                        "body": {
                            "captured": True,
                            "json": {
                                "order_id": "ORD-W1",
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
                                "order_id": "ORD-W1",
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
                            "span_id": "b" * 16,
                            "parent_span_id": None,
                            "name": "POST /orders/checkout",
                            "kind": "server",
                            "status": "ok",
                            "started_at": now.isoformat(),
                            "finished_at": (now + timedelta(milliseconds=20)).isoformat(),
                            "duration_ms": 20.0,
                        },
                        {
                            "span_id": "c" * 16,
                            "parent_span_id": "b" * 16,
                            "name": "HTTP POST inventory.internal/v1/inventory/check",
                            "kind": "client",
                            "status": "ok",
                            "started_at": (now + timedelta(milliseconds=2)).isoformat(),
                            "finished_at": (now + timedelta(milliseconds=8)).isoformat(),
                            "duration_ms": 6.0,
                            "request_snapshot": {
                                "method": "POST",
                                "url": "http://inventory.internal/v1/inventory/check",
                                "body": {
                                    "captured": True,
                                    "json": {
                                        "order_id": "ORD-W1",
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
                            "span_id": "d" * 16,
                            "parent_span_id": "b" * 16,
                            "name": "HTTP POST pricing.internal/v1/pricing/calculate",
                            "kind": "client",
                            "status": "ok",
                            "started_at": (now + timedelta(milliseconds=10)).isoformat(),
                            "finished_at": (now + timedelta(milliseconds=17)).isoformat(),
                            "duration_ms": 7.0,
                            "request_snapshot": {
                                "method": "POST",
                                "url": "http://pricing.internal/v1/pricing/calculate",
                                "body": {
                                    "captured": True,
                                    "json": {
                                        "order_id": "ORD-W1",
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
        job1 = ReplayRepository(db).create_job(
            trace_obj.id,
            {"profile": "normal", "target_app": "checkout-service"},
        )
        # Create an expired-lease job to verify recovery
        stale_job = ReplayJob(
            trace_id=trace_obj.id,
            status="running",
            worker_id="dead-worker",
            attempts=1,
            max_attempts=3,
            lease_expires_at=now - timedelta(minutes=5),
            fault_configuration={"profile": "http_500", "target_app": "checkout-service"},
        )
        db.add(stale_job)
        db.commit()
        stale_id = stale_job.id

    # Two concurrent worker runs should claim distinct jobs without double-claiming
    claimed = await asyncio.gather(
        process_one_job(sf, worker_id="w-1"),
        process_one_job(sf, worker_id="w-2"),
    )
    assert set(claimed) == {job1.id, stale_id}

    with sf() as db:
        repo = ReplayRepository(db)
        done1 = repo.get_job(job1.id)
        done2 = repo.get_job(stale_id)
        assert done1 is not None and done1.status == "completed"
        assert done1.result is not None and done1.result.response_match is True
        assert done2 is not None and done2.status == "completed"
        assert done2.result is not None and done2.result.replayed_status == 500
