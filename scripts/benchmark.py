from __future__ import annotations

import asyncio
import json
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.database import Base, get_engine, get_session_factory, reset_engine  # noqa: E402
from app.replay.engine import ReplayEngine  # noqa: E402
from app.repositories.project_repo import ProjectRepository  # noqa: E402
from app.repositories.replay_repo import ReplayRepository  # noqa: E402
from app.repositories.trace_repo import TraceRepository  # noqa: E402
from app.schemas.dto import FaultConfiguration, TraceIngestRequest  # noqa: E402
from timecapsule import TimeCapsule  # noqa: E402

from demo.checkout_service.app.main import create_app as create_demo_app  # noqa: E402
from worker.replay_worker import process_one_job  # noqa: E402


async def bench_sdk_overhead(iterations: int = 200) -> dict[str, Any]:
    """Compare raw FastAPI request latency vs TimeCapsule SDK-instrumented latency."""
    plain_app = FastAPI()

    @plain_app.post("/ping")
    async def ping_plain() -> JSONResponse:
        return JSONResponse({"ok": True})

    class _NoopTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(status_code=202, request=request)

    inst_app = FastAPI()
    capsule = TimeCapsule(
        service_name="bench-svc",
        api_key="tc_live_bench",
        capture_request_body=True,
        capture_response_body=True,
        exporter_client=httpx.Client(transport=_NoopTransport()),
    )
    capsule.instrument(inst_app)

    @inst_app.post("/ping")
    async def ping_inst() -> JSONResponse:
        return JSONResponse({"ok": True})

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=plain_app), base_url="http://bench.local"
    ) as client:
        plain_times: list[float] = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            await client.post("/ping", json={"item": "bench"})
            plain_times.append((time.perf_counter() - t0) * 1000.0)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=inst_app), base_url="http://bench.local"
    ) as client:
        inst_times: list[float] = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            await client.post("/ping", json={"item": "bench"})
            inst_times.append((time.perf_counter() - t0) * 1000.0)

    capsule.flush(timeout=5.0)
    capsule.shutdown(timeout=2.0)

    plain_avg = statistics.mean(plain_times)
    inst_avg = statistics.mean(inst_times)
    return {
        "iterations": iterations,
        "baseline_avg_ms": round(plain_avg, 3),
        "instrumented_avg_ms": round(inst_avg, 3),
        "overhead_avg_ms": round(inst_avg - plain_avg, 3),
        "instrumented_p95_ms": round(sorted(inst_times)[int(iterations * 0.95) - 1], 3),
    }


def _sample_ingest_payload(idx: int) -> TraceIngestRequest:
    now = datetime.now(UTC)
    return TraceIngestRequest.model_validate(
        {
            "trace_id": f"{idx:032x}",
            "root_span_id": f"{idx + 1:016x}",
            "service_name": "checkout-service",
            "environment": "benchmark",
            "request_method": "POST",
            "request_path": "/orders/checkout",
            "request_status": 200,
            "started_at": now.isoformat(),
            "finished_at": (now + timedelta(milliseconds=12)).isoformat(),
            "duration_ms": 12.0,
            "status": "ok",
            "sanitized_request_snapshot": {
                "method": "POST",
                "path": "/orders/checkout",
                "headers": {"content-type": "application/json"},
                "body": {
                    "captured": True,
                    "json": {
                        "order_id": f"ORD-{idx}",
                        "customer_id": "CUST-BENCH",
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
                        "order_id": f"ORD-{idx}",
                        "customer_id": "CUST-BENCH",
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
                    "span_id": f"{idx + 1:016x}",
                    "parent_span_id": None,
                    "name": "POST /orders/checkout",
                    "kind": "server",
                    "status": "ok",
                    "started_at": now.isoformat(),
                    "finished_at": (now + timedelta(milliseconds=12)).isoformat(),
                    "duration_ms": 12.0,
                },
                {
                    "span_id": f"{idx + 1000:016x}",
                    "parent_span_id": f"{idx + 1:016x}",
                    "name": "HTTP POST inventory.internal/v1/inventory/check",
                    "kind": "client",
                    "status": "ok",
                    "started_at": (now + timedelta(milliseconds=1)).isoformat(),
                    "finished_at": (now + timedelta(milliseconds=5)).isoformat(),
                    "duration_ms": 4.0,
                    "request_snapshot": {
                        "method": "POST",
                        "url": "http://inventory.internal/v1/inventory/check",
                        "body": {
                            "captured": True,
                            "json": {
                                "order_id": f"ORD-{idx}",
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
                    "span_id": f"{idx + 2000:016x}",
                    "parent_span_id": f"{idx + 1:016x}",
                    "name": "HTTP POST pricing.internal/v1/pricing/calculate",
                    "kind": "client",
                    "status": "ok",
                    "started_at": (now + timedelta(milliseconds=6)).isoformat(),
                    "finished_at": (now + timedelta(milliseconds=10)).isoformat(),
                    "duration_ms": 4.0,
                    "request_snapshot": {
                        "method": "POST",
                        "url": "http://pricing.internal/v1/pricing/calculate",
                        "body": {
                            "captured": True,
                            "json": {
                                "order_id": f"ORD-{idx}",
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
    )


async def run_benchmarks() -> dict[str, Any]:
    sdk_res = await bench_sdk_overhead(200)

    with tempfile.TemporaryDirectory() as tmpdir:
        db_url = f"sqlite:///{Path(tmpdir) / 'bench.db'}"
        reset_engine(db_url)
        Base.metadata.create_all(bind=get_engine())
        sf = get_session_factory()

        ingest_count = 100
        with sf() as db:
            proj = ProjectRepository(db).create_project("BenchProj")
            trace_repo = TraceRepository(db)

            t0 = time.perf_counter()
            trace_ids: list[str] = []
            for i in range(1, ingest_count + 1):
                tr, _ = trace_repo.ingest_trace(proj.id, _sample_ingest_payload(i))
                trace_ids.append(tr.id)
            ingest_elapsed = time.perf_counter() - t0

            # Dashboard retrieval latency
            dash_latencies: list[float] = []
            for _ in range(20):
                d0 = time.perf_counter()
                trace_repo.get_dashboard_metrics(proj.id)
                trace_repo.list_traces(project_id=proj.id, page=1, page_size=20)
                dash_latencies.append((time.perf_counter() - d0) * 1000.0)

            sample_trace = trace_repo.get_trace_detail(trace_ids[0])
            assert sample_trace is not None

        # Single replay execution latency
        demo_app = create_demo_app(replay_mode=True)
        engine = ReplayEngine()
        replay_latencies: list[float] = []
        for _ in range(25):
            r0 = time.perf_counter()
            await engine.execute_replay(
                trace_record=sample_trace,
                spans=list(sample_trace.spans),
                fault_config=FaultConfiguration(profile="normal"),
                asgi_app=demo_app,
            )
            replay_latencies.append((time.perf_counter() - r0) * 1000.0)

        # Concurrent replay worker processing (20 jobs across 4 concurrent worker loops)
        job_count = 20
        with sf() as db:
            r_repo = ReplayRepository(db)
            for idx in range(job_count):
                r_repo.create_job(
                    trace_ids[idx],
                    {"profile": "normal", "target_app": "checkout-service"},
                )

        async def worker_drain(wid: str) -> int:
            done = 0
            while True:
                jid = await process_one_job(sf, worker_id=wid, asgi_app=demo_app)
                if jid is None:
                    return done
                done += 1

        c0 = time.perf_counter()
        counts = await asyncio.gather(*(worker_drain(f"bench-w-{w}") for w in range(4)))
        conc_elapsed = time.perf_counter() - c0

        get_engine().dispose()

        return {
            "sdk_instrumentation_overhead": sdk_res,
            "trace_ingestion_throughput": {
                "traces_ingested": ingest_count,
                "total_seconds": round(ingest_elapsed, 3),
                "traces_per_sec": round(ingest_count / ingest_elapsed, 2),
            },
            "replay_duration": {
                "iterations": 25,
                "avg_ms": round(statistics.mean(replay_latencies), 3),
                "p95_ms": round(sorted(replay_latencies)[int(25 * 0.95) - 1], 3),
            },
            "dashboard_retrieval_latency": {
                "iterations": 20,
                "avg_ms": round(statistics.mean(dash_latencies), 3),
                "max_ms": round(max(dash_latencies), 3),
            },
            "concurrent_replay_processing": {
                "jobs_total": job_count,
                "workers": 4,
                "jobs_per_worker": counts,
                "total_seconds": round(conc_elapsed, 3),
                "jobs_per_sec": round(job_count / conc_elapsed, 2),
            },
        }


if __name__ == "__main__":
    results = asyncio.run(run_benchmarks())
    print(json.dumps(results, indent=2))
