from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ["TIMECAPSULE_ENV"] = "test"
os.environ["TIMECAPSULE_SKIP_CACHE"] = "1"
os.environ["TIMECAPSULE_ADMIN_EMAIL"] = "admin@timecapsule.test"
os.environ["TIMECAPSULE_ADMIN_PASSWORD"] = "test-admin-password-123"
os.environ["TIMECAPSULE_SECRET_KEY"] = "test-secret-key-at-least-32-chars-long"

from app.core.database import Base, get_engine, reset_engine  # noqa: E402
from app.core.rate_limit import rate_limiter  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_timecapsule.db"


@pytest.fixture()
def client(db_path: Path) -> TestClient:
    db_url = f"sqlite:///{db_path}"
    os.environ["TIMECAPSULE_DATABASE_URL"] = db_url
    rate_limiter.reset()
    reset_engine(db_url)
    Base.metadata.create_all(bind=get_engine())
    app = create_app()
    with TestClient(app) as tc:
        yield tc


@pytest.fixture()
def authed_client(client: TestClient) -> tuple[TestClient, dict[str, str]]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@timecapsule.test", "password": "test-admin-password-123"},
    )
    assert resp.status_code == 200
    csrf = resp.json()["csrf_token"]
    return client, {"X-CSRF-Token": csrf}
