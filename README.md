# CloudPulse — Infrastructure Monitoring & Anomaly Detection

CloudPulse is a defensive observability portfolio project. It collects CPU, memory, disk, network counters and uptime from the host running its FastAPI agent, stores snapshots in SQLite, evaluates configurable thresholds, detects unusual readings with a rolling z-score, and displays the results in a React dashboard.

> **Scope and safety:** this version monitors the machine running the agent. It is not an AWS/Azure/GCP account monitor. The `/api/services/check` endpoint performs an HTTP GET against a submitted URL, and the API has no authentication by default. Keep it on a trusted network or add authentication before public exposure. Prometheus exposition is included as an integration point; a Prometheus server and Grafana dashboard are future enhancements.

## Features

- Host resource metrics with five-second dashboard refresh
- Historical CPU, memory and disk charts
- Configurable threshold alerts with warning/critical severity
- Explainable rolling z-score anomaly detection
- HTTP service health checks via API
- Prometheus-compatible `/metrics` endpoint
- SQLite persistence with Docker Compose volume
- Pytest tests for alerting and anomaly logic

## Architecture

```text
Browser (React + TypeScript + Vite)
                |
                | HTTP / JSON
                v
        FastAPI backend
         /          \
  psutil agent   SQLite storage
       |              |
 host counters   snapshots / alerts / anomalies
```

- `collect_metrics()` reads host counters with `psutil`.
- `persist_evaluation()` stores each sample, writes threshold alerts, and records anomaly detections from the last 30 samples (minimum 8 samples, z-score >= 3).
- `/metrics` exposes a Prometheus text endpoint for external scrapers.
- Threshold changes are held in memory for the current backend process.

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | React 19, TypeScript, Vite, Recharts, lucide-react |
| Backend | Python 3.11+, FastAPI, psutil, Pydantic, httpx |
| Storage | SQLite file (`cloudpulse.db` by default) |
| Tests | pytest |
| Deployment | Docker Compose, Render (`render.yaml`), Vercel-ready frontend |

## Requirements

Python 3.11+, Node.js 20+. Docker Desktop is optional.

## Project structure

```text
.
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI routes and app setup
│   │   ├── monitor.py       # psutil host metrics collection
│   │   ├── engine.py        # threshold evaluation + z-score anomalies
│   │   ├── storage.py       # SQLite connection and schema setup
│   │   ├── schemas.py       # Pydantic request models
│   │   └── config.py        # environment-backed settings
│   ├── tests/test_engine.py
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── pytest.ini
│   └── .env.example
├── frontend/
│   ├── src/
│   ├── package.json
│   └── .env.example
├── docker-compose.yml
├── render.yaml
├── LICENSE
└── README.md
```

## Run locally (Windows PowerShell)

### Backend (terminal 1)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs

### Frontend (terminal 2)

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open http://localhost:5173

## Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -q
```

## Docker

From the project root: `docker compose up --build`. Open http://localhost:5173.

In Docker Desktop, the backend reports container-level resource metrics, not necessarily the full Windows host. For host-level metrics, run the backend directly on the host.

## Configuration

| Variable | Location | Default | Purpose |
|---|---|---|---|
| `APP_NAME` | `backend/.env` | `CloudPulse API` | API display name |
| `DATABASE_PATH` | `backend/.env` | `cloudpulse.db` | SQLite file path |
| `CPU_ALERT_THRESHOLD` | `backend/.env` | `85` | CPU alert percentage |
| `MEMORY_ALERT_THRESHOLD` | `backend/.env` | `90` | Memory alert percentage |
| `DISK_ALERT_THRESHOLD` | `backend/.env` | `90` | Disk alert percentage |
| `CORS_ORIGINS` | `backend/.env` | `http://localhost:5173` | Comma-separated allowed origins |
| `VITE_API_URL` | `frontend/.env` | `http://localhost:8000` | Backend URL used by the dashboard |

## API

- `GET /api/health`
- `GET /api/metrics/current` — collects and stores one sample
- `GET /api/metrics/history?minutes=60`
- `GET /api/alerts`
- `GET /api/anomalies`
- `POST /api/settings/thresholds` with `{ "cpu": 85, "memory": 90, "disk": 90 }`
- `POST /api/services/check` with `{ "name": "Example", "url": "https://example.com" }`
- `GET /metrics` — Prometheus text format

## Deploy

- **Backend:** deploy the `backend` directory as a Python/Docker web service. `render.yaml` is included for Render; it uses the Docker runtime, root directory `backend`, and `/api/health` as the health check. Set `CORS_ORIGINS` to the deployed frontend URL and use a persistent disk or managed database before relying on production history.
- **Frontend:** deploy the `frontend` directory to Vercel with `VITE_API_URL` set to the backend URL. Build command: `npm run build`. Output directory: `dist`.
- **Local full stack:** `docker compose up --build`.

## Production hardening before public use

Add authentication/authorization, HTTPS, rate limiting, retention policies, managed database migrations, secret management, and stricter service-check destination allowlists. Do not expose an unauthenticated monitoring API to the public internet.

## License

MIT — see [LICENSE](LICENSE).
