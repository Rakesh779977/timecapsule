from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"


def _wait_http(url: str, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.4)
    raise TimeoutError(f"Timed out waiting for {url}")


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_file = Path(tmpdir) / "e2e_timecapsule.db"
        env = os.environ.copy()
        env["TIMECAPSULE_ENV"] = "development"
        env["TIMECAPSULE_DATABASE_URL"] = f"sqlite:///{db_file}"
        env["TIMECAPSULE_ADMIN_EMAIL"] = "admin@timecapsule.local"
        env["TIMECAPSULE_ADMIN_PASSWORD"] = "timecapsule-admin-dev"
        env["TIMECAPSULE_SECRET_KEY"] = "e2e-secret-key-at-least-32-characters-long"
        env["TIMECAPSULE_CORS_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"
        env["TIMECAPSULE_COOKIE_SECURE"] = "false"
        env["TIMECAPSULE_WORKER_POLL_INTERVAL_SECONDS"] = "0.5"
        env["PYTHONPATH"] = f"{BACKEND_DIR}{os.pathsep}{ROOT_DIR}"

        # 1. Run migrations & seed demo data
        subprocess.run(
            [sys.executable, str(ROOT_DIR / "scripts" / "cli.py"), "bootstrap"],
            cwd=str(ROOT_DIR),
            env=env,
            check=True,
        )

        procs: list[subprocess.Popen[bytes]] = []
        try:
            api_proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--app-dir",
                    str(BACKEND_DIR),
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                ],
                cwd=str(ROOT_DIR),
                env=env,
            )
            procs.append(api_proc)

            worker_proc = subprocess.Popen(
                [sys.executable, str(ROOT_DIR / "worker" / "replay_worker.py")],
                cwd=str(ROOT_DIR),
                env=env,
            )
            procs.append(worker_proc)

            npm_cmd = "npx.cmd" if os.name == "nt" else "npx"
            fe_proc = subprocess.Popen(
                [npm_cmd, "vite", "preview", "--host", "localhost", "--port", "5173"],
                cwd=str(FRONTEND_DIR),
                env=env,
            )
            procs.append(fe_proc)

            _wait_http("http://localhost:8000/api/v1/health", timeout=30.0)
            _wait_http("http://localhost:5173", timeout=30.0)

            pw_env = env.copy()
            pw_env["PLAYWRIGHT_BASE_URL"] = "http://localhost:5173"
            pw_res = subprocess.run(
                [npm_cmd, "playwright", "test", "--reporter=list"],
                cwd=str(FRONTEND_DIR),
                env=pw_env,
            )
            return pw_res.returncode
        finally:
            for p in procs:
                if p.poll() is None:
                    p.terminate()
            for p in procs:
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()


if __name__ == "__main__":
    raise SystemExit(main())
