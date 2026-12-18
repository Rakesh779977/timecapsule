from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import sys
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


async def run_worker() -> None:
    settings = get_settings()
    settings.validate_production_secrets()

    worker_id = os.environ.get("TIMECAPSULE_WORKER_ID", settings.worker_id)
    poll_interval = settings.worker_poll_interval_seconds
    lease_seconds = settings.worker_lease_seconds
    max_delay_ms = settings.replay_max_injected_delay_ms
    session_factory = get_session_factory()

    stop_event = asyncio.Event()

    def _handle_signal(*_args: Any) -> None:
        logger.info("Shutdown signal received; stopping replay worker %s", worker_id)
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(ValueError, OSError):
            signal.signal(sig, _handle_signal)

    logger.info("TimeCapsule replay worker '%s' started (poll=%.2fs)", worker_id, poll_interval)
    while not stop_event.is_set():
        processed = await process_one_job(
            session_factory,
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            max_delay_ms=max_delay_ms,
        )
        if processed is not None:
            continue
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)

    logger.info("Replay worker '%s' exited cleanly.", worker_id)


if __name__ == "__main__":
    asyncio.run(run_worker())
