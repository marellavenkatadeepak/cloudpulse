# CloudPulse — Uptime, Latency & Synthetic Monitoring

CloudPulse is a defensive observability portfolio project. It monitors HTTP endpoints safely, stores check history, groups consecutive failures into incidents, calculates uptime and latency percentiles, detects latency anomalies with a rolling z-score, and exposes Prometheus metrics. A React dashboard provides the analyst experience.

**Live demo:** [cloudpulse-inky.vercel.app](https://cloudpulse-inky.vercel.app) · **API health:** [cloudpulse-api-swart.vercel.app/api/health](https://cloudpulse-api-swart.vercel.app/api/health) · **Prometheus:** [cloudpulse-api-swart.vercel.app/metrics](https://cloudpulse-api-swart.vercel.app/metrics) · **Database:** Neon PostgreSQL

> **Scope and safety:** CloudPulse performs HTTP `GET`/`HEAD` requests against endpoints you configure. It never scans ports, reads files, or connects to private networks. Checks are a reliability signal, not a security guarantee. The optional host agent reports counters for the machine running the API and is disabled on serverless deployments.

## What is implemented

- **Synthetic HTTP monitors** with method, expected status, timeout and per-user ownership.
- **SSRF-safe checking:** only `http`/`https`, no embedded credentials, hostname resolution, private/loopback/link-local/metadata blocking, and redirects re-validated on every hop.
- **Analyst accounts:** JWT authentication, first registered user becomes administrator, per-user monitors and audit history.
- **Incident lifecycle:** a configurable number of consecutive failures opens an incident; the next successful check resolves it.
- **Explainable latency anomalies:** rolling z-score over recent successful checks, with value, baseline and standard-deviation explanation.
- **Reliability metrics:** 24-hour uptime ratio, success count, average/p50/p95 latency and open incidents.
- **Prometheus exposition:** `/metrics` with per-monitor up/uptime/latency and global counters. A provisioned Grafana dashboard is included.
- **Scheduled checks:** a secret-protected `/api/cron/check` endpoint, wired to a GitHub Actions schedule.
- **Rate limiting** on authentication and check endpoints.
- **Optional host agent** using `psutil` with a 60-minute host history for local/container deployments.
- **Data retention:** scheduled cleanup removes old checks, anomalies and resolved incidents.
- **Production plumbing:** Vercel Python function entrypoint with path-rewrite middleware, Neon PostgreSQL support, Dockerfile with non-root user and health check, Docker Compose, GitHub Actions CI, scheduled-check workflow and Dependabot.

## Architecture

```text
Browser (React + TypeScript + Vite)
                |
                | HTTPS / JSON + JWT
                v
        FastAPI (Vercel function or Docker)
         /        |             \
  SSRF guard   PostgreSQL      psutil host agent
       |       (Neon/SQLite)    (optional, local)
       v
  target HTTP endpoint

Prometheus <--- /metrics --- FastAPI
Grafana    <--- provisioned dashboard
GitHub Actions ---> /api/cron/check (scheduled checks)
```

- `checker.perform_check()` validates the URL, follows redirects manually, re-validates each hop, and measures latency without downloading response bodies.
- `engine.record_check()` persists a check, updates incident state and runs anomaly detection.
- `prometheus.render_metrics()` exposes aggregate and per-monitor gauges.
- The backend is stateless apart from the database, so it runs on Vercel Functions, Render, or any container platform.

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | React 19, TypeScript, Vite, Recharts, lucide-react |
| Backend | Python 3.12, FastAPI, SQLAlchemy, Pydantic, httpx |
| Auth | bcrypt password hashing, PyJWT |
| Storage | PostgreSQL (Neon) in production, SQLite for local/tests |
| Observability | Prometheus text exposition, Grafana dashboard, Docker Compose |
| Tests | pytest, FastAPI TestClient |
| Deployment | Vercel (API + frontend), Neon PostgreSQL, Docker fallback |

## Requirements

Python 3.12+, Node.js 20+, npm. Docker Desktop is optional but recommended for the full observability stack.

## Run locally (Windows PowerShell)

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs

The first account registered at `/api/auth/register` becomes the administrator. You can also create an account from the dashboard.

### Frontend

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open http://localhost:5173

### Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -q
```

The suite covers SSRF blocking, auth, monitor ownership, checks, incidents, anomalies, rate limiting, Prometheus output, cron secrets and host-metric toggling.

## Docker and observability stack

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

Prometheus scrapes `backend:8000/metrics`, and Grafana provisions the **CloudPulse — Uptime & Latency** dashboard automatically. Set `METRICS_TOKEN` when the metrics endpoint is exposed publicly; then configure Prometheus with the matching bearer token.

In Docker Desktop the optional host agent reports container-level counters, not necessarily the full Windows host. Run the backend directly on the host for host-level metrics.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./cloudpulse.db` | SQLAlchemy connection string |
| `CLOUDPULSE_SECRET_KEY` | development value | JWT signing key; set a long random value in production |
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

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Liveness and database connectivity |
| `GET` | `/api/version` | Feature flags and model-like thresholds |
| `POST` | `/api/auth/register` | Create the first admin or a new analyst |
| `POST` | `/api/auth/login` | Form-based OAuth2 token |
| `POST` | `/api/auth/login/json` | JSON login used by the dashboard |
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
3. Use it as `DATABASE_URL`. Keep the provider's SSL requirements.
4. Create the schema once from `backend` with the production URL loaded:
   ```powershell
   python -c "from app.db import init_db; init_db()"
   ```

### 2. Backend on Vercel

1. Import the repository and set the project root to `backend`.
2. Vercel detects Python 3.12 from `backend/.python-version`. The `api/index.py` entrypoint imports the FastAPI app, and `vercel.json` rewrites all paths to it.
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

The rewrite places the original path in `__vercel_path`, and ASGI middleware restores it. This is required because Vercel's internal rewrite replaces the request path.

The backend can alternatively run as a Docker service on Render using `render.yaml` and the same environment variables.

### 3. Frontend on Vercel

1. Import the repository as a second Vercel project.
2. Set the root directory to `frontend` and the framework preset to Vite.
3. Set `VITE_API_URL` to the deployed API URL.
4. Deploy, then add the final Vercel origin to the backend `CORS_ORIGINS` and redeploy the backend.

### 4. Scheduled checks

The `Scheduled checks` GitHub Actions workflow calls `/api/cron/check` every ten minutes. Configure repository secrets:

- `CLOUDPULSE_CRON_URL` — for the verified deployment: `https://cloudpulse-api-swart.vercel.app/api/cron/check`
- `CLOUDPULSE_CRON_SECRET` — the same value as the backend `CRON_SECRET`

Without these secrets the workflow exits successfully and skips the call. The dashboard also runs checks on demand, so scheduled checks are optional.

## Operations and security

- JWT tokens are stored in browser `localStorage` for this portfolio implementation. A hardened deployment would use short-lived httpOnly cookies with CSRF protection.
- Rate limiting is in-process and therefore per serverless instance. Use Redis or the database for distributed enforcement.
- The SSRF guard blocks private, loopback, link-local, reserved, multicast and metadata ranges, and re-validates redirect targets. DNS rebinding remains a residual risk; see [docs/SECURITY.md](docs/SECURITY.md).
- `/metrics` omits target URLs and exposes monitor names/ids only.
- Set both `METRICS_TOKEN` and `CRON_SECRET` in production.
- Retention cleanup runs during scheduled checks and removes data older than `RETENTION_DAYS`.

## Project structure

```text
backend/
  api/            Vercel Python entrypoint
  app/
    main.py       FastAPI routes, auth, middleware
    checker.py    SSRF-safe HTTP checks
    ssrf.py       URL and resolved-address validation
    engine.py     Checks, incidents, anomalies, payloads
    prometheus.py Prometheus text exposition
    monitor.py    Optional psutil host agent
    db.py         SQLAlchemy models and bootstrap
  tests/          Pytest suite
  vercel.json     Serverless routing and function config
frontend/
  src/            React dashboard
prometheus/       Prometheus scrape configuration
grafana/          Provisioned datasource and dashboard
.github/          CI, scheduled checks and Dependabot
docker-compose.yml
render.yaml
```

## Portfolio description

Built CloudPulse, a synthetic uptime and latency monitoring platform with React, TypeScript, FastAPI, SQLAlchemy and PostgreSQL. Implemented SSRF-safe endpoint checks with per-hop redirect validation, JWT analyst accounts, per-user monitors, incident grouping, rolling z-score anomaly detection, uptime/p50/p95 summaries, Prometheus metrics, a provisioned Grafana dashboard, scheduled checks via GitHub Actions, Docker Compose and CI. Designed the check pipeline to avoid downloading response bodies and to reject private or metadata destinations before any request.

## License

MIT — see [LICENSE](LICENSE).
