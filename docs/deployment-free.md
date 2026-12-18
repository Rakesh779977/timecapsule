# Zero-Cost Deployment Guide (Render Free + Neon Free PostgreSQL)

This guide deploys **TimeCapsule** at **$0/month** using:
- **Render Free Web Service** (Docker) running the FastAPI API + embedded async replay worker (`--workers 1`).
- **Render Free Static Site** serving the React/Vite console.
- **Neon Free PostgreSQL** for persistent traces, spans, API keys, and durable replay jobs.

> [!NOTE]
> No paid Render background worker or paid Render Postgres instance is provisioned by [`render.yaml`](../render.yaml).

---

## 1. Architecture Overview

```mermaid
flowchart LR
    Browser["Browser (HTTPS)"] -->|"Static Assets"| Web["timecapsule-web\n(Render Free Static Site)"]
    Browser -->|"API + HttpOnly Cookie + X-CSRF-Token"| API["timecapsule-api\n(Render Free Docker Web, 512 MB, --workers 1)"]
    API -->|"Lifespan asyncio.Task\nTIMECAPSULE_EMBEDDED_WORKER=true"| Worker["Embedded run_worker_loop()"]
    API -->|"Pooled SSL (pool_size=3, max_overflow=2)"| Neon[("Neon Free PostgreSQL\nTraces, Spans, ReplayJobs")]
    Worker -->|"FOR UPDATE SKIP LOCKED + Lease Recovery"| Neon
```

---

## 2. Neon Free PostgreSQL Setup

1. Create a free project at [neon.tech](https://neon.tech) (PostgreSQL 16).
2. In the Neon Console, open **Connection Details** and select the **Pooled connection** string (PgBouncer host ending in `-pooler...`) with SSL enabled:
   ```text
   postgresql://<user>:<password>@ep-<endpoint>-pooler.<region>.aws.neon.tech/<db>?sslmode=require
   ```
3. **Never commit** this connection string to Git. You will paste it into Render as `TIMECAPSULE_DATABASE_URL`.

### How TimeCapsule Adapts to Neon + 512 MB RAM

- **Scheme & SSL preservation**: [`Settings.normalize_database_url`](../backend/app/core/config.py) converts `postgres://` or `postgresql://` to `postgresql+psycopg2://` while preserving all query parameters (`?sslmode=require`, `channel_binding=require`, etc.).
- **Conservative connection pool**: [`_build_engine`](../backend/app/core/database.py) configures `pool_size=3`, `max_overflow=2`, `pool_pre_ping=True`, `pool_recycle=300`, `pool_timeout=15`, and `connect_timeout=10` so a single 512 MB web instance stays lightweight and recovers cleanly when Neon suspends idle compute.
- **No silent SQLite fallback**: When `TIMECAPSULE_ENV=production`, startup refuses `sqlite://` URLs with a `RuntimeError`.

---

## 3. Deploy Blueprint on Render (`render.yaml`)

1. Push this repository to GitHub (`main` branch).
2. In the Render Dashboard, choose **New → Blueprint** and select your repository.
3. Render reads [`render.yaml`](../render.yaml) and creates two free resources:
   - `timecapsule-api` (Free Docker Web Service)
   - `timecapsule-web` (Free Static Site)
4. Supply the initial required environment variables for `timecapsule-api`:
   - `TIMECAPSULE_DATABASE_URL`: Your Neon pooled PostgreSQL URL (`?sslmode=require`).
   - `TIMECAPSULE_ADMIN_EMAIL`: Your administrator login email.
   - `TIMECAPSULE_ADMIN_PASSWORD`: A strong password (minimum 12 characters; startup fails fast in production if left at defaults).
   - `TIMECAPSULE_CORS_ORIGINS`: Temporarily set `https://placeholder.onrender.com` on first deploy.
   - `VITE_API_BASE_URL` (on `timecapsule-web`): Temporarily set `https://placeholder.onrender.com` on first deploy.
   - `TIMECAPSULE_ENV=production`, `TIMECAPSULE_COOKIE_SECURE=true`, `TIMECAPSULE_COOKIE_SAMESITE=none`, `TIMECAPSULE_EMBEDDED_WORKER=true`, and `TIMECAPSULE_SECRET_KEY` (`generateValue: true`) are preconfigured in `render.yaml`.

### Exact Order for Wiring Frontend & Backend URLs

Because Vite inlines `VITE_API_BASE_URL` at **build time** and CORS/cookies require the exact HTTPS origins:

1. Wait for the initial Render Blueprint deploy to generate both service URLs, for example:
   - API URL: `https://timecapsule-api-xxxx.onrender.com`
   - Web URL: `https://timecapsule-web-xxxx.onrender.com`
2. On **`timecapsule-api` → Environment**, update:
   - `TIMECAPSULE_CORS_ORIGINS` = `https://timecapsule-web-xxxx.onrender.com` (exact origin, no trailing slash needed).
   - Save (Render restarts the API automatically).
3. On **`timecapsule-web` → Environment**, update:
   - `VITE_API_BASE_URL` = `https://timecapsule-api-xxxx.onrender.com`
   - Trigger **Manual Deploy → Clear build cache & deploy** so `npm run build` embeds the live API URL into `frontend/dist`.

### Cross-Origin Cookies & CSRF Behavior

Because the static site (`*.onrender.com`) and API (`*.onrender.com`) sit on separate Render subdomains:
- `TIMECAPSULE_COOKIE_SECURE=true` and `TIMECAPSULE_COOKIE_SAMESITE=none` allow the browser to store and send the `HttpOnly` `timecapsule_session` cookie across HTTPS origins (`credentials: 'include'`).
- Login (`POST /api/v1/auth/login`) and session bootstrap (`GET /api/v1/auth/session`) return `csrf_token` in JSON; the frontend caches it in memory and sends `X-CSRF-Token` on all mutating (`POST`/`PUT`/`PATCH`/`DELETE`) requests.

---

## 4. Embedded Worker Operation & Cold-Start Behavior

When `TIMECAPSULE_EMBEDDED_WORKER=true`, [`lifespan`](../backend/app/main.py) starts [`run_worker_loop`](../worker/replay_worker.py) as an in-process `asyncio.Task` alongside the single Uvicorn worker (`--workers 1`):

- **Durable Queueing**: Submitting a replay persists a `ReplayJob` (`status="pending"`) in Neon PostgreSQL before returning `202 Accepted`.
- **Atomic Claiming**: `ReplayRepository.claim_next_job` uses `SELECT ... FOR UPDATE SKIP LOCKED`, heartbeats, and `60s` leases.
- **Cold Starts & Spin-Down Limitation**:
  - Render Free Web Services **spin down after ~15 minutes of inactivity**.
  - **The embedded replay worker does NOT run while the API service is asleep.**
  - Pending jobs remain safely stored in Neon PostgreSQL. If a job was mid-execution during spin-down, its lease expires; when any HTTP request wakes the API again, the newly started embedded worker automatically recovers expired leases (`recover_expired_leases()`) and completes pending jobs.
  - The frontend polls `GET /api/v1/replays/{job_id}` while a job is `pending` or `running`, and stores `?job=...` in the URL so refreshing the browser keeps showing live job status.

---

## 5. Free-Tier Quotas & Limitations

| Platform | Free Tier Constraints |
|---|---|
| **Render Free Web Service** | 512 MB RAM, shared CPU, spins down after inactivity (~15 min), 750 free instance hours/month, cold starts take ~30–60s. |
| **Render Free Static Site** | Global CDN static hosting, generous bandwidth quota for developer tools. |
| **Neon Free PostgreSQL** | 0.5 GB storage limit per project, compute auto-suspends after inactivity (first wake-up query adds ~0.5–2s latency). |

---

## 6. Migrating to an Independent Worker Later

When you outgrow the free tier and want continuous background processing even without HTTP traffic:

1. Set `TIMECAPSULE_EMBEDDED_WORKER=false` on `timecapsule-api` (this disables the in-process worker loop immediately).
2. Add a paid Render Background Worker service (`type: worker`, `plan: starter`) pointing to `dockerfilePath: ./worker/Dockerfile` with the same `TIMECAPSULE_DATABASE_URL`, `TIMECAPSULE_SECRET_KEY`, and `TIMECAPSULE_ADMIN_PASSWORD`.
3. Optionally increase `TIMECAPSULE_DB_POOL_SIZE` and Uvicorn `--workers` once running on an instance with >512 MB RAM.

No application code changes are required—the standalone `worker/replay_worker.py` and the embedded loop share the exact same `process_one_job` implementation.
