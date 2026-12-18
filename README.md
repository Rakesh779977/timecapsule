# TimeCapsule

> **"Replay the bug, not the guess."**

TimeCapsule is a production debugging and deterministic execution replay platform for Python **FastAPI** applications and **HTTPX** dependencies.

Instead of guessing why a production request failed from incomplete log lines, developers instrument their service with `timecapsule-sdk`, inspect the full parent-child span waterfall, replay the captured execution inside an isolated worker with zero external network access, inject controlled faults, and inspect structural JSON differences side-by-side.

---

## Key Features

- **Installable Python SDK (`timecapsule-sdk`)**: Pure ASGI FastAPI/Starlette middleware, `contextvars` parent-child span propagation, `TimeCapsuleTransport` wrapper for `httpx.AsyncClient` / `httpx.Client`, and a bounded, non-blocking background exporter with retry backoff and graceful shutdown flushing.
- **Default-On Privacy & Secret Redaction**: Automatically redacts `Authorization`, `Cookie`, `Set-Cookie`, `X-API-Key`, passwords, tokens, and configurable JSON fields; enforces payload size caps; skips binary/streaming payloads; and supports per-trace deletion and retention purging.
- **Deterministic Replay Engine**: Matches outbound HTTP calls against recorded `client` span fixtures in FIFO order by `(method, normalized_url, canonical_body_sha256)`. Blocks real outbound HTTP sockets during replay and emits `UNMATCHED_DEPENDENCY` diagnostics when an execution diverges into an unrecorded call.
- **7 Fault Injection Profiles**: `normal`, `http_500`, `connection_error`, `timeout`, `injected_latency`, `custom_status`, and `selected_dependency_failure`.
- **Structural Execution Comparison**: Computes HTTP status deltas, recursive JSON path diffs (`changed`, `missing`, `unexpected`, `type_mismatch`) with configurable `ignored_json_paths`, dependency match diagnostics, and duration deltas.
- **Durable PostgreSQL Job Queue**: Independent `replay_worker.py` claims `ReplayJob` rows atomically using `SELECT ... FOR UPDATE SKIP LOCKED`, maintains heartbeats, recovers expired leases, and enforces retry limits.
- **Developer Console (React + TypeScript + Tailwind)**: Dark-first UI featuring real telemetry charts, paginated trace search, interactive waterfall timeline, replay workspace, service health summaries, and project/API-key settings.
- **Working Demo (`checkout-service`)**: Instrumented FastAPI service with reproducible dependency scenarios (`healthy`, `inventory_503`, `pricing_timeout`, `slow_dependency`, `retry_recovered`, `unexpected_response`).

---

## Architecture Overview

```mermaid
flowchart LR
    Caller["Client"] -->|"HTTP"| Checkout["checkout-service\n(FastAPI + timecapsule-sdk)"]
    Checkout -->|"TimeCapsuleTransport"| Upstreams["Simulated / Live Dependencies"]
    Checkout -->|"Bounded Async Queue"| API["TimeCapsule API\n(FastAPI)"]
    API -->|"SQLAlchemy 2"| PG[("PostgreSQL 16\n+ FOR UPDATE SKIP LOCKED")]
    Worker["Replay Worker"] -->|"Claim & Heartbeat"| PG
    Worker -->|"Isolated ASGITransport"| Engine["Replay Engine\n(Network Isolated)"]
    UI["React Dashboard"] -->|"HttpOnly Session + CSRF"| API
```

For detailed sequence, ER, and worker state diagrams, see:
- [`docs/architecture.md`](docs/architecture.md)
- [`docs/replay-engine.md`](docs/replay-engine.md)
- [`docs/sdk-integration.md`](docs/sdk-integration.md)
- [`docs/security.md`](docs/security.md)
- [`docs/deployment.md`](docs/deployment.md)
- [`docs/deployment-free.md`](docs/deployment-free.md) **(Zero-cost Render Free + Neon Free guide)**
- [`docs/benchmarks.md`](docs/benchmarks.md)

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Backend API** | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL 16, Uvicorn |
| **Python SDK** | `timecapsule-sdk` (`httpx`, `starlette`, `contextvars`, bounded `queue.Queue` exporter) |
| **Replay Worker** | Independent Python async worker with PostgreSQL `FOR UPDATE SKIP LOCKED` + lease recovery |
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, React Router, Recharts, Lucide |
| **Testing & CI** | Pytest, Vitest, Testing Library, Playwright, Ruff, MyPy, ESLint, GitHub Actions |

---

## Quickstart with Docker Compose

Start PostgreSQL, database migrations, seeded demo traces, API server, independent replay worker, `checkout-service` demo, and frontend console in one command:

```bash
cp .env.example .env
docker compose up --build
```

Then open **`http://localhost:5173`**, click **Launch Replay Console**, and sign in with the default local dev credentials from `.env.example`:
- Email: `admin@timecapsule.local`
- Password: `timecapsule-admin-dev`

---

## Zero-Cost Cloud Deployment (Render Free + Neon Free)

TimeCapsule can be deployed at **$0/month** using a single Render Free Docker Web Service (FastAPI + embedded async replay worker via `TIMECAPSULE_EMBEDDED_WORKER=true`), a Render Free Static Site (React/Vite), and Neon Free PostgreSQL.

See the full step-by-step guide in [`docs/deployment-free.md`](docs/deployment-free.md) and the blueprint in [`render.yaml`](render.yaml).

---

## Local Development (Without Docker)

### 1. Python Environment, Migrations & Seed Data

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate

pip install -r backend/requirements-dev.txt
pip install --no-deps -e sdk/python

# Bootstrap SQLite (or PostgreSQL if TIMECAPSULE_DATABASE_URL is set):
python scripts/cli.py bootstrap
```

### 2. Start Backend API, Replay Worker & Frontend

In three terminals:

```bash
# Terminal 1 — Backend API
uvicorn app.main:app --app-dir backend --reload --port 8000

# Terminal 2 — Independent Replay Worker
python worker/replay_worker.py

# Terminal 3 — Frontend Console
cd frontend && npm install && npm run dev
```

Open `http://localhost:5173`.

---

## Compelling Replay Walkthrough

1. Sign into the TimeCapsule Console (`http://localhost:5173/app`).
2. Click **Generate Demo Trace** in the sidebar and choose **Inventory 503 Failure** (or **Healthy Checkout**).
3. Inspect the resulting **Execution Waterfall** showing the `SERVER` root span and child `HTTP` client spans (including retry attempts).
4. Click **Replay Trace** (try `normal` first to verify fixture matching without network calls, then run `http_500` or `selected_dependency_failure`).
5. Inspect the **Replay Workspace** to view consumed fixtures, status transitions (`200 -> 500`), and highlighted JSON path differences (`$.status`, `$.total`).

---

## Running Tests & Quality Checks

```bash
# Python lint, static typing, and unit/integration tests (Backend, SDK, Worker, Demo)
ruff check backend sdk worker demo scripts
mypy backend/app sdk/python/timecapsule
pytest -v

# Frontend typecheck, ESLint, Vitest unit tests, and production Vite build
cd frontend
npm run typecheck
npm run lint
npm test
npm run build

# End-to-End Playwright test (requires running backend, worker, and frontend)
npm run test:e2e
```

## Running Benchmarks

```bash
python scripts/benchmark.py
```

Measured results are documented in [`docs/benchmarks.md`](docs/benchmarks.md).

---

## Known Limitations

- Replay v1 supports **FastAPI/Starlette** ASGI endpoints and outgoing HTTP calls instrumented via **`TimeCapsuleTransport` / `SyncTimeCapsuleTransport`**.
- Direct database side effects, arbitrary filesystem I/O, raw sockets, and non-HTTPX network protocols are not virtualized during replay.
- Dynamic fields such as server timestamps or random UUIDs require `ignored_json_paths` for exact match assertions.

## Roadmap

- OpenTelemetry OTLP/JSON ingest adapter
- Pluggable SQLAlchemy query fixture recorder
- Multi-tenant RBAC and SSO support

## License

[MIT](LICENSE)
