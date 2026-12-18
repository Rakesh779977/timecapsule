# TimeCapsule — Implementation Plan

**"Replay the bug, not the guess."**

## Architecture & Engineering Decisions

### 1. Monorepo Layout
`C:\Users\rakesh\.gemini\antigravity\scratch\timecapsule/`
- `backend/`: FastAPI API, SQLAlchemy 2 async/sync repository layer, Alembic migrations, Replay Engine, ingestion & dashboard APIs, session + API key auth, tests.
- `sdk/python/`: Installable `timecapsule-sdk` package (`timecapsule` module) with FastAPI/Starlette middleware, `contextvars` trace/span propagation, `TimeCapsuleTransport` (wraps `httpx.AsyncBaseTransport` and `httpx.BaseTransport`), configurable sanitization/redaction, bounded `asyncio`/thread-safe background exporter with retries & graceful shutdown.
- `demo/checkout_service/`: Realistic FastAPI `checkout-service` (`POST /orders/checkout`, inventory check, pricing calculation, simulated dependency transport profiles for healthy, 503, timeout, slow dependency, unexpected payload, retry behavior), instrumented with `timecapsule-sdk`, plus CLI/seed scenarios.
- `worker/`: Standalone `replay_worker.py` claiming `ReplayJob` rows via PostgreSQL `FOR UPDATE SKIP LOCKED` (with lease expiry/heartbeat recovery, retry limit, error capture) and executing replays via the isolated Replay Engine against registered ASGI target apps (no real outbound network calls).
- `frontend/`: React + TypeScript + Vite + Tailwind CSS + Recharts + Lucide + React Router + TanStack Query dark-first developer observability dashboard (Landing, Dashboard, Traces, Trace Detail with interactive waterfall, Replay Workspace with fault selector & JSON diff, Services, Settings).
- `docs/`: `architecture.md`, `replay-engine.md`, `sdk-integration.md`, `security.md`, `deployment.md`, `benchmarks.md` with Mermaid diagrams and verified benchmark output.
- `infrastructure/` & root deployment files: `docker-compose.yml`, `render.yaml`, `.github/workflows/ci.yml`, `scripts/cli.py`, `scripts/benchmark.py`.

### 2. Database & Compatibility Strategy
- Primary target: **PostgreSQL 16** with `JSONB` columns, composite indexes (`trace_id`, `(project_id, started_at)`, `(service_id, status)`, `(status, created_at)`), and `SELECT ... FOR UPDATE SKIP LOCKED` for concurrent worker job claiming.
- Portable SQLAlchemy 2 types (`JSONType = JSONB().with_variant(JSON(), "sqlite")`, `UUIDType`) so the exact same models, Alembic migrations, and tests run cleanly against PostgreSQL in Docker/CI/Render and against SQLite in local Windows test environments without PostgreSQL installed.

### 3. Security & Auth Model
- Admin authentication: env-configured admin email/password (`TIMECAPSULE_ADMIN_EMAIL`, `TIMECAPSULE_ADMIN_PASSWORD`), PBKDF2-HMAC-SHA256 / bcrypt salted password hashing, signed `HttpOnly` session cookies (`SameSite=Lax`, `Secure` in production), CSRF double-submit / header verification (`X-CSRF-Token`) on state-changing authenticated requests.
- Production safety: startup validation refuses insecure default secrets (`TIMECAPSULE_SECRET_KEY`, admin password) when `TIMECAPSULE_ENV=production`.
- Ingestion API keys: `tc_live_<random>` generated once, stored solely as SHA-256 hash (`key_hash`) + prefix display (`key_prefix`), never logged or returned after creation.
- Rate limiting on login and trace ingestion endpoints.

### 4. Replay Engine & Isolation Guarantees
- During replay, the target ASGI application (e.g. `demo.checkout_service.app.main:create_app()` or registered ASGI app adapter) is invoked in-process via `httpx.ASGITransport` with its outbound `httpx` transport replaced by `ReplayTransport` (and global `httpx.AsyncClient` / `httpx.Client` safety guard option / fixture transport binding so no real external socket is ever opened).
- Deterministic FIFO fixture matching on `(method, normalized_url, request_body_fingerprint)` with fallback diagnostic on mismatch (`UNMATCHED_DEPENDENCY`).
- Fault profiles: `normal`, `http_500`, `connection_error`, `timeout`, `injected_latency` (capped at `10000ms`), `custom_status`, `selected_dependency_failure` (targeting dependency index, span name, or URL substring).
- Structured JSON diff engine computing HTTP status delta, JSON path additions/removals/changes, ignored-path filtering, dependency match summary, duration delta, and exception diff.

## Phased Execution
1. **Phase 1**: Monorepo scaffold, core config, SQLAlchemy models, Alembic migrations, Dockerfiles & Compose, architecture docs.
2. **Phase 2**: Backend API (auth, projects, API keys, trace ingestion, trace queries, services, replay endpoints) + comprehensive pytest suite.
3. **Phase 3**: `timecapsule-sdk` implementation + unit/integration tests.
4. **Phase 4**: Replay Engine + Replay Worker + concurrency/fault/comparison tests.
5. **Phase 5**: `checkout-service` demo app + end-to-end replay verification + seed data.
6. **Phase 6**: React/TypeScript frontend + Vitest tests + Playwright E2E tests.
7. **Phase 7**: Benchmarks (`docs/benchmarks.md`), linting (Ruff, MyPy, ESLint, TypeScript), security & secret review.
8. **Phase 8**: Git initialization, GitHub Actions CI, Render blueprint (`render.yaml`), GitHub publish / live deployment check (reporting any auth blockers explicitly).
