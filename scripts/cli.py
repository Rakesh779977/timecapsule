from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import get_session_factory  # noqa: E402
from app.repositories.project_repo import ProjectRepository  # noqa: E402
from app.repositories.replay_repo import ReplayRepository  # noqa: E402
from app.repositories.trace_repo import TraceRepository  # noqa: E402
from app.schemas.dto import TraceIngestRequest  # noqa: E402

from worker.replay_worker import process_one_job  # noqa: E402


def cmd_migrate() -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        check=True,
    )


async def seed_demo_traces(project_id: str) -> list[str]:
    """Generate genuine SDK-captured traces from checkout-service scenarios and run one replay."""
    from timecapsule import TimeCapsule

    from demo.checkout_service.app.main import create_app

    captured_payloads: list[dict[str, Any]] = []

    class _CaptureTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            captured_payloads.append(json.loads(request.read().decode("utf-8")))
            return httpx.Response(status_code=202, json={"status": "captured"}, request=request)

    sync_client = httpx.Client(transport=_CaptureTransport())
    capsule = TimeCapsule(
        service_name="checkout-service",
        environment="development",
        api_url="http://localhost:8000",
        api_key="tc_live_seed",
        capture_request_body=True,
        capture_response_body=True,
        exporter_client=sync_client,
    )
    demo_app = create_app(replay_mode=False, capsule=capsule)

    scenarios = [
        "healthy",
        "retry_recovered",
        "slow_dependency",
        "inventory_503",
        "pricing_timeout",
        "unexpected_response",
    ]

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=demo_app),
        base_url="http://demo.local",
    ) as client:
        for scenario in scenarios:
            await client.post(f"/scenarios/trigger/{scenario}")

    capsule.flush(timeout=5.0)
    capsule.shutdown(timeout=2.0)

    session_factory = get_session_factory()
    trace_ids: list[str] = []
    with session_factory() as db:
        trace_repo = TraceRepository(db)
        for item in captured_payloads:
            dto = TraceIngestRequest.model_validate(item)
            trace_obj, _ = trace_repo.ingest_trace(project_id, dto)
            trace_ids.append(trace_obj.id)

        # Create and execute an initial replay on the first failed trace if available
        if trace_ids:
            target = next(
                (
                    tid
                    for tid in trace_ids
                    if (t := trace_repo.get_trace_detail(tid)) and t.status == "error"
                ),
                trace_ids[0],
            )
            ReplayRepository(db).create_job(
                trace_record_id=target,
                fault_configuration={"profile": "normal", "target_app": "checkout-service"},
            )

    await process_one_job(session_factory, worker_id="seed-worker")
    return trace_ids


def cmd_bootstrap(write_env: str | None = None) -> None:
    cmd_migrate()
    settings = get_settings()
    session_factory = get_session_factory()

    with session_factory() as db:
        proj_repo = ProjectRepository(db)
        project = proj_repo.get_project_by_name("TimeCapsule Demo")
        if project is None:
            project = proj_repo.create_project(
                name="TimeCapsule Demo",
                description="Default project for checkout-service recording and replay.",
            )
        existing_keys = proj_repo.list_api_keys(project.id)
        raw_key = ""
        if not existing_keys:
            _, raw_key = proj_repo.create_api_key(project.id, "checkout-service-default")

        existing_traces = TraceRepository(db).list_traces(
            project_id=project.id, page=1, page_size=1
        )
        need_seed = existing_traces["total"] == 0

    if write_env and raw_key:
        env_path = Path(write_env)
        env_path.parent.mkdir(parents=True, exist_ok=True)
        env_path.write_text(f"DEMO_TIMECAPSULE_API_KEY={raw_key}\n", encoding="utf-8")

    seeded_ids: list[str] = []
    if need_seed:
        seeded_ids = asyncio.run(seed_demo_traces(project.id))

    print(
        json.dumps(
            {
                "project_id": project.id,
                "project_name": project.name,
                "admin_email": settings.admin_email,
                "api_key_created": raw_key if raw_key else "(already exists)",
                "seeded_traces": len(seeded_ids),
            },
            indent=2,
        )
    )


def cmd_create_key(project_name: str, key_name: str) -> None:
    session_factory = get_session_factory()
    with session_factory() as db:
        proj_repo = ProjectRepository(db)
        project = proj_repo.get_project_by_name(project_name)
        if project is None:
            project = proj_repo.create_project(name=project_name)
        api_key, raw_key = proj_repo.create_api_key(project.id, key_name)
        print(
            json.dumps(
                {
                    "project_id": project.id,
                    "key_id": api_key.id,
                    "key_prefix": api_key.key_prefix,
                    "raw_key": raw_key,
                },
                indent=2,
            )
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="TimeCapsule management CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", help="Run Alembic database migrations")

    boot = sub.add_parser(
        "bootstrap", help="Run migrations, create demo project, API key, and seed traces"
    )
    boot.add_argument(
        "--write-env", default=None, help="Optional path to write DEMO_TIMECAPSULE_API_KEY"
    )

    ck = sub.add_parser("create-key", help="Create an ingestion API key for a project")
    ck.add_argument("--project", default="TimeCapsule Demo")
    ck.add_argument("--name", default="sdk-key")

    args = parser.parse_args()
    if args.command == "migrate":
        cmd_migrate()
    elif args.command == "bootstrap":
        cmd_bootstrap(write_env=args.write_env)
    elif args.command == "create-key":
        cmd_create_key(args.project, args.name)


if __name__ == "__main__":
    main()
