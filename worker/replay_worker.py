from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import socket
import sys
import uuid
from pathlib import Path
from typing import Any

# Ensure backend and repo root are importable when launched directly
ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import get_session_factory  # noqa: E402
from app.replay.engine import ReplayEngine  # noqa: E402
from app.repositories.replay_repo import ReplayRepository  # noqa: E402
from app.repositories.trace_repo import TraceRepository  # noqa: E402
from app.schemas.dto import FaultConfiguration  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
)
logger = logging.getLogger("timecapsule.worker")


def generate_worker_id(prefix: str = "worker") -> str:
    """Generate a unique worker identifier per process/instance."""
    host = socket.gethostname() or "host"
    return f"{prefix}-{host}-{os.getpid()}-{uuid.uuid4().hex[:8]}"


async def _heartbeat_loop(
    session_factory: sessionmaker[Session],
    job_id: str,
    worker_id: str,
    lease_seconds: int,
    stop_event: asyncio.Event,
) -> None:
    interval = max(1.0, lease_seconds / 3.0)
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            break
        except TimeoutError:
            with session_factory() as hb_db:
                ReplayRepository(hb_db).heartbeat(job_id, worker_id, lease_seconds)


async def process_one_job(
    session_factory: sessionmaker[Session],
    *,
    worker_id: str,
    lease_seconds: int = 60,
    max_delay_ms: int = 10000,
    asgi_app: Any | None = None,
) -> str | None:
    """Claim and execute at most one replay job. Returns job_id if a job was processed."""
    with session_factory() as db:
        replay_repo = ReplayRepository(db)
        replay_repo.recover_expired_leases()
        job = replay_repo.claim_next_job(worker_id=worker_id, lease_seconds=lease_seconds)
        if job is None:
            return None
        job_id = job.id
        trace_record_id = job.trace_id
        fault_raw = dict(job.fault_configuration or {})

    logger.info("Worker %s claimed replay job %s for trace %s", worker_id, job_id, trace_record_id)
    hb_stop = asyncio.Event()
    hb_task = asyncio.create_task(
        _heartbeat_loop(session_factory, job_id, worker_id, lease_seconds, hb_stop)
    )

    try:
        with session_factory() as db:
            trace = TraceRepository(db).get_trace_detail(trace_record_id)
            if trace is None:
                raise RuntimeError(f"Trace {trace_record_id} not found for replay job {job_id}")

            target_app = str(fault_raw.pop("target_app", "") or "") or None
            fault_config = FaultConfiguration.model_validate(fault_raw)
            engine = ReplayEngine(max_delay_ms=max_delay_ms)
            outcome = await engine.execute_replay(
                trace_record=trace,
                spans=list(trace.spans),
                fault_config=fault_config,
                target_app_name=target_app,
                asgi_app=asgi_app,
            )

            ReplayRepository(db).complete_job(
                job_id,
                original_status=outcome["original_status"],
                replayed_status=outcome["replayed_status"],
                original_response=outcome["original_response"],
                replayed_response=outcome["replayed_response"],
                response_match=outcome["response_match"],
                differences=outcome["differences"],
                dependency_matches=outcome["dependency_matches"],
                execution_metadata=outcome["execution_metadata"],
            )
            logger.info(
                "Completed replay job %s (status %s -> %s, match=%s)",
                job_id,
                outcome["original_status"],
                outcome["replayed_status"],
                outcome["response_match"],
            )
            return job_id
    except asyncio.CancelledError:
        logger.warning("Worker %s cancelled while processing replay job %s", worker_id, job_id)
        raise
    except Exception as exc:
        logger.exception("Replay job %s failed: %s", job_id, exc)
        with session_factory() as db:
            ReplayRepository(db).fail_job(job_id, f"{type(exc).__name__}: {exc}")
        return job_id
    finally:
        hb_stop.set()
        hb_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await hb_task


async def run_worker_loop(
    stop_event: asyncio.Event,
    *,
    worker_id: str | None = None,
    session_factory: sessionmaker[Session] | None = None,
    poll_interval: float | None = None,
    lease_seconds: int | None = None,
    max_delay_ms: int | None = None,
    asgi_app: Any | None = None,
) -> None:
    """Reusable async worker loop safe for both standalone processes and FastAPI lifespan."""
    settings = get_settings()
    resolved_worker_id = worker_id or generate_worker_id("embedded")
    resolved_factory = session_factory or get_session_factory()
    resolved_poll = (
        poll_interval if poll_interval is not None else settings.worker_poll_interval_seconds
    )
    resolved_lease = lease_seconds if lease_seconds is not None else settings.worker_lease_seconds
    resolved_delay = (
        max_delay_ms if max_delay_ms is not None else settings.replay_max_injected_delay_ms
    )

    logger.info(
        "TimeCapsule replay worker '%s' started (poll=%.2fs, lease=%ds)",
        resolved_worker_id,
        resolved_poll,
        resolved_lease,
    )
    try:
        while not stop_event.is_set():
            try:
                processed = await process_one_job(
                    resolved_factory,
                    worker_id=resolved_worker_id,
                    lease_seconds=resolved_lease,
                    max_delay_ms=resolved_delay,
                    asgi_app=asgi_app,
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception(
                    "Replay worker '%s' encountered transient loop error: %s",
                    resolved_worker_id,
                    exc,
                )
                processed = None

            if processed is not None:
                continue
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop_event.wait(), timeout=resolved_poll)
    except asyncio.CancelledError:
        logger.info("Replay worker '%s' cancelled; shutting down.", resolved_worker_id)
        raise
    finally:
        logger.info("Replay worker '%s' exited cleanly.", resolved_worker_id)


async def run_worker() -> None:
    """Standalone replay worker entrypoint installing OS signal handlers."""
    settings = get_settings()
    settings.validate_production_secrets()

    worker_id = os.environ.get("TIMECAPSULE_WORKER_ID") or generate_worker_id(settings.worker_id)
    stop_event = asyncio.Event()

    def _handle_signal(*_args: Any) -> None:
        logger.info("Shutdown signal received; stopping replay worker %s", worker_id)
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(ValueError, OSError):
            signal.signal(sig, _handle_signal)

    await run_worker_loop(stop_event, worker_id=worker_id)


if __name__ == "__main__":
    asyncio.run(run_worker())
