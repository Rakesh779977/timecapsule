# Deployment Guide

## 1. Local Development with Docker Compose

Start PostgreSQL, Backend API (with Alembic migrations), Demo Seeder, Replay Worker, Checkout Demo Service, and Frontend Dashboard:

```bash
cp .env.example .env
docker compose up --build
```

Exposed local endpoints:
- **Frontend Console**: `http://localhost:5173`
- **Backend API**: `http://localhost:8000/api/v1/health`
- **Checkout Demo Service**: `http://localhost:8001/health`

## 2. Zero-Cost Render + Neon Deployment (`render.yaml`)

This repository's [`render.yaml`](../render.yaml) is configured for **100% free** deployment:
- `timecapsule-api`: Render Free Docker Web Service running FastAPI + the embedded replay worker (`TIMECAPSULE_EMBEDDED_WORKER=true`, `--workers 1`) and `alembic upgrade head` on startup.
- `timecapsule-web`: Render Free Static Site (`cd frontend && npm ci && npm run build`, SPA rewrite `/* -> /index.html`).
- **External Neon Free PostgreSQL**: Supplied via `TIMECAPSULE_DATABASE_URL`.

For the complete setup walkthrough, Neon pooling notes, Render URL ordering, and cold-start behavior, see [`docs/deployment-free.md`](deployment-free.md).
