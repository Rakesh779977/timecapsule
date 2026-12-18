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

## 2. Deploying on Render (`render.yaml`)

This repository includes a Render Blueprint ([`render.yaml`](../render.yaml)) defining:
- `timecapsule-db`: Managed PostgreSQL database (`plan: free` — note Render free PostgreSQL expires after 30 days unless upgraded).
- `timecapsule-api`: Docker-based FastAPI web service running `alembic upgrade head` on startup with `/api/v1/health` checks (`plan: free`).
- `timecapsule-replay-worker`: Docker-based independent replay worker (`plan: starter` — Render background workers require a paid plan).
- `timecapsule-web`: Static React/Vite site (`npm ci && npm run build`, SPA rewrite `/* -> /index.html`).

### Required Environment Variables in Production

| Variable | Service | Notes |
|---|---|---|
| `TIMECAPSULE_ENV` | API & Worker | `production` |
| `TIMECAPSULE_SECRET_KEY` | API & Worker | >= 32 char random secret |
| `TIMECAPSULE_ADMIN_EMAIL` | API | Administrator login email |
| `TIMECAPSULE_ADMIN_PASSWORD` | API | >= 12 char strong password |
| `TIMECAPSULE_COOKIE_SECURE` | API | `true` |
| `TIMECAPSULE_COOKIE_SAMESITE` | API | `none` (when frontend and API use separate Render subdomains over HTTPS) |
| `TIMECAPSULE_CORS_ORIGINS` | API | Exact HTTPS origin of `timecapsule-web` |
| `VITE_API_BASE_URL` | Frontend | Exact HTTPS URL of `timecapsule-api` |
