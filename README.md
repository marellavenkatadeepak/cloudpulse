# CloudPulse — Uptime, Latency & Synthetic Monitoring

[![CI](https://github.com/marellavenkatadeepak/cloudpulse/actions/workflows/ci.yml/badge.svg)](https://github.com/marellavenkatadeepak/cloudpulse/actions/workflows/ci.yml)
[![Scheduled checks](https://github.com/marellavenkatadeepak/cloudpulse/actions/workflows/schedule.yml/badge.svg)](https://github.com/marellavenkatadeepak/cloudpulse/actions/workflows/schedule.yml)
[![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-8-646CFF?logo=vite&logoColor=white)](https://vite.dev/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

CloudPulse is a defensive observability platform. It monitors HTTP endpoints safely, stores check history, groups consecutive failures into incidents, calculates uptime and latency percentiles, detects latency anomalies with a rolling z-score, and exposes Prometheus metrics. A React dashboard provides the analyst experience.

**Live demo:** [cloudpulse-inky.vercel.app](https://cloudpulse-inky.vercel.app)  
**API health:** [cloudpulse-api-swart.vercel.app/api/health](https://cloudpulse-api-swart.vercel.app/api/health)  
**Prometheus:** [cloudpulse-api-swart.vercel.app/metrics](https://cloudpulse-api-swart.vercel.app/metrics)  
**Database:** Neon PostgreSQL (`aws-ap-southeast-1`)

> **Scope and safety:** CloudPulse performs HTTP `GET`/`HEAD` requests against endpoints you configure. It never scans ports, reads files, or connects to private networks. Checks are a reliability signal, not a security guarantee. The optional host agent reports counters for the machine running the API and is disabled on serverless deployments.

---

## Checkout outage walkthrough

[Watch the 60-second walkthrough](https://marellavenkatadeepak.github.io/marella-portfolio/cloudpulse.mp4) · [Read the transcript and reproduce the investigation](INCIDENT_WORKBENCH.md)

Follow a 503 response from the service map to the candidate change, the CodeLens findings and a draft recovery plan. The video uses a local frontend with synthetic monitoring data and a captured response from the sample outage handler.

## Screenshots

![CloudPulse dashboard with synthetic monitoring data](docs/screenshots/cloudpulse-dashboard.jpg)

The screenshot uses synthetic data. To investigate an example, sign in and select **Incident workbench → Replay sample outage**. Compare a network outage with a checkout code regression. An HTTP error response shows a service answered the request. Inspect the status change in the [checkout fixture](https://github.com/marellavenkatadeepak/cloudpulse-sre-demo) before attributing it to a deployment.

The checks are simulated. GitHub history and the CodeLens review are live inputs. The suggested cause still needs deployment evidence. [Replay instructions and limitations](INCIDENT_WORKBENCH.md).

---

## Table of Contents

- [Screenshots](#screenshots)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Repository Layout](#repository-layout)
- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [API Reference](#api-reference)
- [Testing](#testing)
- [Docker & Observability Stack](#docker--observability-stack)
- [CI/CD & Scheduled Checks](#cicd--scheduled-checks)
- [Deployment](#deployment)
- [Operations & Security](#operations--security)
- [Work Log](#work-log)
- [License](#license)

---

## Features

### Monitoring

- **Synthetic HTTP monitors** with method, expected status, timeout and per-user ownership.
- **SSRF-safe checking:** only `http`/`https`, no embedded credentials, hostname resolution, private/loopback/link-local/metadata blocking, and redirects re-validated on every hop.
- **No body downloads:** latency is measured without downloading response bodies.
- **Per-monitor history** and on-demand or scheduled checks.

### Reliability analytics

- **Incident lifecycle:** a configurable number of consecutive failures opens an incident; the next successful check resolves it.
- **Explainable latency anomalies:** rolling z-score over recent successful checks, with value, baseline and standard-deviation explanation.
- **Reliability metrics:** 24-hour uptime ratio, success count, average/p50/p95 latency and open incidents.
- **Dashboard:** authentication, stats, monitors, check-all, latency chart, incident list and anomalies.

### Observability

- **Prometheus exposition:** `/metrics` with per-monitor up/uptime/latency and global counters.
- **Provisioned Grafana dashboard:** datasource and dashboard provisioned automatically in Docker Compose.
- **Optional host agent:** `psutil` counters with a 60-minute host history for local/container deployments (`ENABLE_HOST_METRICS=1`).

### Platform

- **Analyst accounts:** httpOnly cookie sessions with CSRF protection, first registered user becomes administrator, per-user monitors and audit history. Bearer tokens remain supported for API clients.
- **Rate limiting** on authentication and check endpoints.
- **Data retention:** scheduled cleanup removes old checks, anomalies and resolved incidents.
- **Production plumbing:** Vercel Python function entrypoint with path-rewrite middleware, Neon PostgreSQL support, Dockerfile with non-root user and health check, Docker Compose, GitHub Actions CI, scheduled-check workflow and Dependabot.

---

## Tech Stack

### Backend

| Package | Version | Role |
|---|---|---|
| `fastapi` | 0.165.0 | REST API framework |
| `uvicorn[standard]` | 0.55.0 | ASGI server |
| `SQLAlchemy` | 2.1.9 | ORM and persistence |
| `pydantic` | 2.14.4 | Request/response models |
| `python-dotenv` | 1.2.4 | `.env` loading |
| `python-multipart` | 0.0.34 | Form login parsing |
| `httpx` | 0.29.0 | Outbound HTTP checks |
| `psutil` | 7.2.2 | Optional host metrics |
| `psycopg2-binary` | 2.9.10 | PostgreSQL driver |
| `bcrypt` | 5.0.0 | Password hashing |
| `PyJWT` | 2.10.1 | Access tokens |
| `pytest` | 9.2.0 | Test runner (dev) |

Runtime: **Python 3.12** on Vercel (`.python-version`), Python 3.12+ locally.

### Frontend

| Package | Version | Role |
|---|---|---|
| `react` / `react-dom` | 19.3.1 | UI runtime |
| `vite` | 8.4.0 | Build tool and dev server |
| `typescript` | 7.0.2 | Type checking |
| `recharts` | 3.11.3 | Latency charts |
| `lucide-react` | 1.84.0 | Icons |
| `@vitejs/plugin-react` | 6.3.0 | React plugin |

Runtime: **Node.js 20+**, npm 10+.

Interface: built on the **Wayfind** operations theme from Together AI's Hallmark skill — Chivo Mono throughout, square 2px ink rules, a light board with a single ink plate for the chart and recent checks, cobalt for live state and amber for the figures. Layout references come from Kombai Gallery monitoring and dashboard collections.

### Infrastructure

- **Vercel** — Python serverless API + static Vite dashboard.
- **Neon PostgreSQL** — managed database.
- **Prometheus + Grafana** — local observability stack via Docker Compose.
- **GitHub Actions** — CI plus a scheduled-check workflow.
- **Dependabot** — pip, npm and GitHub Actions updates.

---

## Architecture

```text
Browser (React 19 + TypeScript + Vite)
                │
                │ HTTPS / JSON + JWT
                ▼
        FastAPI (Vercel function or Docker)
         /        │              \
  SSRF guard   PostgreSQL      psutil host agent
       │       (Neon/SQLite)    (optional, local)
       ▼
  target HTTP endpoint

Prometheus ◄─── /metrics ─── FastAPI
Grafana    ◄─── provisioned dashboard
GitHub Actions ───► /api/cron/check (scheduled checks)
```

- `checker.perform_check()` validates the URL, follows redirects manually, re-validates each hop, and measures latency without downloading response bodies.
- `engine.record_check()` persists a check, updates incident state and runs anomaly detection.
- `prometheus.render_metrics()` exposes aggregate and per-monitor gauges.
- The backend is stateless apart from the database, so it runs on Vercel Functions, Render, or any container platform.

---

## Repository Layout

```text
backend/
  api/index.py          Vercel Python serverless entrypoint
  app/
    main.py             FastAPI routes, auth, middleware
    auth.py             Registration, login, JWT, roles
    checker.py          SSRF-safe HTTP checks
    ssrf.py             URL and resolved-address validation
    engine.py           Checks, incidents, anomalies, payloads
    prometheus.py       Prometheus text exposition
    monitor.py          Optional psutil host agent
    ratelimit.py        Database-backed rate limiting (in-process fallback)
    storage.py          Retention cleanup helpers
    db.py               SQLAlchemy models and bootstrap
    schemas.py          Pydantic models
    config.py           Settings and DB URL normalization
  tests/                Pytest suite (48 tests)
  requirements.txt
  requirements-dev.txt
  vercel.json
  Dockerfile
frontend/
  src/                  React dashboard
prometheus/             Prometheus scrape configuration
grafana/                Provisioned datasource and dashboard
docs/SECURITY.md        Security model and residual risks
.github/
  workflows/ci.yml
  workflows/schedule.yml
  dependabot.yml
docker-compose.yml
render.yaml
```

---

## Prerequisites

| Requirement | Version |
|---|---|
| Python | 3.12+ |
| Node.js | 20+ |
| npm | 10+ |
| PostgreSQL | Optional — SQLite is the local default |
| Docker Desktop | Optional — full Prometheus/Grafana stack |

---

## Quick Start

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

- API docs: <http://localhost:8000/docs>
- Health: <http://localhost:8000/api/health>

The first account registered at `/api/auth/register` becomes the administrator. You can also create an account from the dashboard. The dashboard receives httpOnly, SameSite=Lax session cookies and a readable CSRF cookie; state-changing requests send `X-CSRF-Token`.

### Frontend

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open <http://localhost:5173>.

### Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -q
```

Current status: **48 passed**. The suite covers SSRF blocking, auth, monitor ownership, checks, incidents, anomalies, rate limiting, Prometheus output, cron secrets and host-metric toggling.

---

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./cloudpulse.db` | SQLAlchemy connection string |
| `CLOUDPULSE_SECRET_KEY` | development value | JWT signing key — set a long random value in production |
| `CLOUDPULSE_REGISTRATION_ENABLED` | `1` | Allow new account registration |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed browser origins |
| `ENABLE_HOST_METRICS` | `1` | Enable optional `psutil` host counters |
| `FAILURE_THRESHOLD` | `2` | Consecutive failures before an incident opens |
| `ANOMALY_MIN_SAMPLES` | `8` | Minimum successful checks before z-score detection |
| `ANOMALY_ZSCORE` | `3` | Z-score threshold for a latency anomaly |
| `RETENTION_DAYS` | `30` | Age at which checks/anomalies are cleaned up |
| `CHECK_TIMEOUT_SECONDS` | `10` | Default request timeout |
| `MAX_REDIRECTS` | `3` | Redirect hop limit, each hop re-validated |
| `DEFAULT_INTERVAL_SECONDS` | `300` | Suggested check cadence |
| `MAX_MONITORS_PER_USER` | `20` | Monitor quota |
| `RATE_LIMIT_AUTH` | `30` | Auth requests per IP per window |
| `RATE_LIMIT_CHECKS` | `60` | Check requests per user per window |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Rate-limit window |
| `METRICS_TOKEN` | empty | When set, `/metrics` requires this bearer token |
| `CRON_SECRET` | empty | Required bearer token for `/api/cron/check` |
| `VITE_API_URL` | `http://localhost:8000` | Backend URL used by the dashboard |

Generate a production secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Never commit `.env` files or secrets. Only `.env.example` is tracked.

> **Database URL note:** these services use `psycopg2-binary`, so the app normalizes bare `postgresql://` URLs to `postgresql+psycopg2://`. SQLAlchemy 2.1 otherwise defaults to psycopg v3.

---

## API Reference

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Liveness and database connectivity |
| `GET` | `/api/version` | Feature flags and thresholds |
| `POST` | `/api/auth/register` | Create the first admin or a new analyst; sets session cookies |
| `POST` | `/api/auth/login` | Form-based login; sets session cookies |
| `POST` | `/api/auth/login/json` | JSON login used by the dashboard; sets session cookies |
| `POST` | `/api/auth/logout` | Clear the session cookies |
| `GET` | `/api/auth/me` | Current account |
| `GET` | `/api/monitors` | Monitors with 24-hour summaries |
| `POST` | `/api/monitors` | Create a monitor (SSRF-validated) |
| `PATCH` | `/api/monitors/{id}` | Rename, retarget, pause or resume |
| `DELETE` | `/api/monitors/{id}` | Delete a monitor and its history |
| `POST` | `/api/monitors/{id}/check` | Run one check now |
| `POST` | `/api/monitors/check-all` | Check all active monitors for the user |
| `GET` | `/api/monitors/{id}/checks` | Recent checks |
| `GET` | `/api/monitors/{id}/summary` | Uptime/latency summary for a window |
| `GET` | `/api/incidents` | Incident history with monitor names |
| `GET` | `/api/anomalies` | Latency anomalies with explanations |
| `GET` | `/api/stats` | Dashboard aggregate statistics |
| `GET` | `/api/audit` | Per-user audit trail |
| `GET` | `/api/system/current` | Optional host counters |
| `GET` | `/api/system/history` | Optional host history |
| `GET` | `/metrics` | Prometheus text exposition |
| `GET` | `/api/cron/check` | Scheduled check run (secret-protected) |

### Example

```powershell
$token = (Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/auth/login/json `
  -ContentType application/json -Body '{"email":"you@example.com","password":"your-password"}').access_token

$monitor = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/monitors `
  -Headers @{ Authorization = "Bearer $token" } -ContentType application/json `
  -Body '{"name":"Example","url":"https://example.com","expected_status":200,"timeout_seconds":10}'

Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/monitors/$($monitor.id)/check" `
  -Headers @{ Authorization = "Bearer $token" }
```

---

## Docker & Observability Stack

From the project root:

```powershell
docker compose up --build
```

| Service | URL |
|---|---|
| Dashboard | http://localhost:5173 |
| API | http://localhost:8000 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 (`admin` / `admin`) |

Prometheus scrapes `backend:8000/metrics`, and Grafana provisions the **CloudPulse — Uptime & Latency** dashboard automatically. Set `METRICS_TOKEN` when the metrics endpoint is exposed publicly, then configure Prometheus with the matching bearer token.

In Docker Desktop the optional host agent reports container-level counters, not necessarily the full Windows host. Run the backend directly on the host for host-level metrics.

---

## CI/CD & Scheduled Checks

### CI (`ci.yml`)

Runs on every push and pull request to `main`:

1. **Backend** — install `requirements-dev.txt`, run `pytest -q`.
2. **Frontend** — `npm ci`, then `npm run build` (TypeScript + Vite).

### Scheduled checks (`schedule.yml`)

The **Scheduled checks** workflow calls `/api/cron/check` every ten minutes (and on manual dispatch). Configure repository secrets:

| Secret | Value |
|---|---|
| `CLOUDPULSE_CRON_URL` | `https://cloudpulse-api-swart.vercel.app/api/cron/check` |
| `CLOUDPULSE_CRON_SECRET` | The same value as the backend `CRON_SECRET` |

Without these secrets the workflow exits successfully and skips the call. The dashboard also runs checks on demand, so scheduled checks are optional.

### Dependabot

Checks **pip** and **npm** weekly and **GitHub Actions** monthly.

---

## Deployment

The production path uses **Neon PostgreSQL**, a **Vercel Python function** for the API, and a **Vercel static Vite build** for the dashboard. A Docker/Render path is also supported.

### Verified production deployment

| Component | URL |
|---|---|
| Dashboard | https://cloudpulse-inky.vercel.app |
| API | https://cloudpulse-api-swart.vercel.app |
| Health | https://cloudpulse-api-swart.vercel.app/api/health |
| Prometheus | https://cloudpulse-api-swart.vercel.app/metrics |
| Database | Neon project `cloudpulse` (`aws-ap-southeast-1`) |

Verified against the live deployment: health and version, first-user administrator registration, JSON login, SSRF rejection (`127.0.0.1` returns HTTP 422), monitor creation, real HTTPS checks against `example.com` (HTTP 200), incident opening after two consecutive failures and resolution after recovery, `/api/cron/check` with its bearer secret, Prometheus output, CORS preflight from the dashboard origin, and the browser dashboard flow (sign-in, stats, check-all, latency chart, incident list). The GitHub Actions scheduled-check workflow is configured with repository secrets, and a dispatched run completed successfully.

The production API sets `ENABLE_HOST_METRICS=0`; the host agent is a local/Docker feature. `METRICS_TOKEN` is intentionally unset on the public demo so visitors can inspect the exposition, which contains monitor names and ids but never target URLs.

### 1. Database on Neon

1. Create a PostgreSQL project and database.
2. Copy the pooled connection string.
3. Use it as `DATABASE_URL`, keeping the provider's SSL requirements.
4. Create the schema once from `backend` with the production URL loaded:

```powershell
python -c "from app.db import init_db; init_db()"
```

### 2. Backend on Vercel

1. Import the repository and set the project root to `backend`.
2. Vercel detects Python 3.12 from `backend/.python-version`. `api/index.py` imports the FastAPI app, and `vercel.json` rewrites all paths to it.
3. Add production environment variables:
   - `DATABASE_URL`
   - `CLOUDPULSE_SECRET_KEY` (long random value)
   - `CORS_ORIGINS` (the final dashboard origin)
   - `CLOUDPULSE_REGISTRATION_ENABLED`
   - `ENABLE_HOST_METRICS=0`
   - `METRICS_TOKEN` (if `/metrics` is public)
   - `CRON_SECRET`
4. Deploy and verify `GET /api/health` and `GET /api/version`.
5. Register the first account; it becomes the administrator. Disable registration afterwards if the deployment is a personal demo.

The rewrite places the original path in `__vercel_path`, and ASGI middleware restores it — required because Vercel's internal rewrite replaces the request path.

The backend can alternatively run as a Docker service on Render using `render.yaml` and the same environment variables.

### 3. Frontend on Vercel

1. Import the repository as a second Vercel project.
2. Root directory `frontend`, framework preset **Vite**.
3. Set `VITE_API_URL` to the deployed API URL.
4. Deploy, then add the final Vercel origin to backend `CORS_ORIGINS` and redeploy the backend.

---

## Operations & Security

- The dashboard uses httpOnly, SameSite=Lax session cookies proxied same-origin, with double-submit CSRF protection. Bearer tokens remain available for API clients and secret-protected endpoints. There is no server-side session revocation beyond expiry.
- Rate limiting uses shared database counters so serverless instances enforce one budget; if the database is unavailable it degrades to per-instance counting.
- The SSRF guard blocks private, loopback, link-local, reserved, multicast and metadata ranges, and re-validates redirect targets. DNS rebinding remains a residual risk; see [`docs/SECURITY.md`](docs/SECURITY.md).
- `/metrics` omits target URLs and exposes monitor names/ids only.
- Set both `METRICS_TOKEN` and `CRON_SECRET` in production.
- Retention cleanup runs during scheduled checks and removes data older than `RETENTION_DAYS`.
- Checks never download response bodies and never connect to private address space.

---

## Work Log

| Milestone | Summary |
|---|---|
| Checker | SSRF-safe HTTP checks with per-hop redirect validation and no body downloads |
| Engine | Check persistence, incident open/resolve lifecycle, rolling z-score anomalies |
| Reliability | 24-hour uptime, p50/p95 latency, success counts and open incidents |
| Observability | Prometheus exposition + provisioned Grafana dashboard |
| Scheduling | Secret-protected cron endpoint wired to GitHub Actions |
| Platform | httpOnly cookie accounts with CSRF protection, first-user admin, per-user monitors, rate limiting, audit trail |
| Host agent | Optional `psutil` counters with 60-minute history |
| Deployment | Vercel Python 3.12 API + Vite frontend + Neon PostgreSQL, verified end-to-end |
| CI/CD | GitHub Actions tests/build + scheduled checks, Dependabot |
| Dependency modernization | SQLAlchemy 2.1.9 (psycopg2 URL normalization), bcrypt 5, FastAPI 0.165, uvicorn 0.55, React 19.3, Vite 8.4, TypeScript 7, Recharts 3, lucide-react 1.84; all 48 tests and production builds green |
| Bundle optimization | Split React, Recharts and icons into separate chunks; every production asset is now below the 500 kB warning threshold |
| Security hardening | Added API/frontend security headers; removed demo accounts from production (rate limiting and the security model were already in place) |
| Distributed rate limiting | Moved auth/check limit counters into a shared `rate_limit_counters` table so all serverless instances enforce one budget, with an in-process fallback |
| Cookie sessions | Moved dashboard auth from `localStorage` to httpOnly, SameSite=Lax cookies proxied same-origin, with double-submit CSRF headers and origin checks |
| Interface redesign | Rebuilt auth and dashboard in the Wayfind operations system: Chivo Mono, square 2px ink rules, ruled monitor board, one ink plate for the chart and checks, cobalt live marks and amber figures |
| Final QA | Re-ran the 48-test suite, corrected the documented test count, confirmed the CI build is green, and re-verified live health, Prometheus metrics, dashboard rendering and security headers |
| Social previews | Added Open Graph and Twitter card metadata with the sign-in screenshot so shared demo links render a real preview; verified live |

---

## Portfolio Description

Built **CloudPulse**, a synthetic uptime and latency monitoring platform with React, TypeScript, FastAPI, SQLAlchemy and PostgreSQL. Implemented SSRF-safe endpoint checks with per-hop redirect validation, JWT analyst accounts, per-user monitors, incident grouping, rolling z-score anomaly detection, uptime/p50/p95 summaries, Prometheus metrics, a provisioned Grafana dashboard, scheduled checks via GitHub Actions, Docker Compose and CI. Designed the check pipeline to avoid downloading response bodies and to reject private or metadata destinations before any request.

---

## Related Projects

Part of a three-project portfolio:

- [CodeLens](https://codelens-rosy.vercel.app) — AI-assisted static code review.
- [Sentinel](https://sentinel-green-tau.vercel.app) — explainable phishing and URL threat triage.

---

## License

MIT — see [LICENSE](LICENSE).

## Social sign-in

[Google and GitHub configuration](backend/SOCIAL_LOGIN.md)
