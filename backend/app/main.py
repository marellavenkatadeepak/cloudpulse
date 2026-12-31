"""CloudPulse API: synthetic uptime monitoring, incidents and latency anomalies."""
from __future__ import annotations

import asyncio
import hmac
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Iterable
from urllib.parse import parse_qsl, urlencode

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from . import reliability, passkeys, social, auth, checker, config, engine, monitor, prometheus, ratelimit, ssrf
from .db import (
    AuditLog,
    HostSnapshot,
    Incident,
    LatencyAnomaly,
    Monitor,
    MonitorCheck,
    SessionLocal,
    User,
    engine as db_engine,
    init_db,
    utcnow,
)
from .schemas import LoginRequest, MonitorCreate, MonitorUpdate, RegisterRequest, TokenResponse
from .security import CsrfMiddleware, SecurityHeadersMiddleware


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


class VercelRewritePathMiddleware:
    """Restore the original path that Vercel places in a rewrite query parameter."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            pairs = parse_qsl(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True)
            original = None
            kept = []
            for key, value in pairs:
                if key == "__vercel_path":
                    original = value
                else:
                    kept.append((key, value))
            if original is not None:
                scope = dict(scope)
                scope["path"] = "/" + original.lstrip("/")
                scope["raw_path"] = scope["path"].encode("utf-8")
                scope["query_string"] = urlencode(kept).encode("latin-1")
        await self.app(scope, receive, send)


app = FastAPI(
    title="CloudPulse API",
    version="2.0.0",
    description="Synthetic uptime monitoring, incident tracking and explainable latency anomaly detection.",
    lifespan=lifespan,
)

app.add_middleware(
    CsrfMiddleware,
    auth_cookie=auth.ACCESS_COOKIE,
    csrf_cookie=auth.CSRF_COOKIE,
    allowed_origins=set(config.CORS_ORIGINS),
    exempt_paths={"/api/auth/login", "/api/auth/login/json", "/api/auth/register"},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(VercelRewritePathMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
ratelimit.configure(db_engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def user_dict(user: User) -> dict:
    return {"id": user.id, "email": user.email, "display_name": user.display_name, "role": user.role}


def get_current_user(
    request: Request,
    token: str | None = Depends(auth.oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    token = auth.token_from_request(request, token)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = auth.decode_access_token(token)
    user = db.query(User).filter(User.email == payload.get("sub"), User.is_active == 1).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found or inactive",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def audit(db: Session, user: User | None, action: str, target: str | None = None, details: dict | None = None) -> None:
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            target=target,
            details=json.dumps(details) if details else None,
        )
    )
    db.commit()


def get_owned_monitor(db: Session, user: User, monitor_id: int) -> Monitor:
    row = db.query(Monitor).filter(Monitor.id == monitor_id, Monitor.user_id == user.id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return row


def enforce_check_limit(user: User) -> None:
    allowed, retry_after = ratelimit.LIMITER.allow(
        f"checks:user:{user.id}", config.RATE_LIMIT_CHECKS, config.RATE_LIMIT_WINDOW_SECONDS
    )
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Check rate limit reached. Try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )


def secret_matches(supplied: str, expected: str) -> bool:
    return bool(supplied) and hmac.compare_digest(supplied, expected)


def supplied_secret(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.query_params.get("secret", "").strip()


@app.get("/")
def root():
    return {"service": "cloudpulse-api", "version": app.version, "docs": "/docs", "health": "/api/health"}


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.query(User).limit(1).all()
    return {
        "status": "ok",
        "service": "cloudpulse-api",
        "version": app.version,
        "host_metrics": config.ENABLE_HOST_METRICS,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/version")
def version():
    return {
        "version": app.version,
        "registration_enabled": config.REGISTRATION_ENABLED,
        "host_metrics": config.ENABLE_HOST_METRICS,
        "failure_threshold": config.FAILURE_THRESHOLD,
        "anomaly_min_samples": config.ANOMALY_MIN_SAMPLES,
        "anomaly_zscore": config.ANOMALY_ZSCORE,
        "max_monitors_per_user": config.MAX_MONITORS_PER_USER,
    }


# ---------------------------------------------------------------- authentication


@app.post("/api/auth/register", response_model=TokenResponse)
def register(payload: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    ratelimit.enforce(request, "auth", config.RATE_LIMIT_AUTH, config.RATE_LIMIT_WINDOW_SECONDS)
    if not config.REGISTRATION_ENABLED:
        raise HTTPException(status_code=403, detail="Registration is disabled")
    if db.query(User).filter(User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    role = "admin" if db.query(User).count() == 0 else "analyst"
    user = User(
        email=payload.email,
        display_name=payload.display_name.strip(),
        hashed_password=auth.hash_password(payload.password),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    audit(db, user, "account.registered", payload.email, {"role": role})
    token = auth.create_access_token(user.email, user.role)
    auth.set_auth_cookies(response, token)
    return {"access_token": token, "token_type": "bearer", "user": user_dict(user)}


@app.post("/api/auth/login", response_model=TokenResponse)
def login(
    request: Request,
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    ratelimit.enforce(request, "auth", config.RATE_LIMIT_AUTH, config.RATE_LIMIT_WINDOW_SECONDS)
    user = db.query(User).filter(User.email == form.username.strip().lower(), User.is_active == 1).first()
    if not user or not auth.verify_password(form.password, user.hashed_password):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user.last_login_at = utcnow()
    db.commit()
    audit(db, user, "account.login", user.email)
    token = auth.create_access_token(user.email, user.role)
    auth.set_auth_cookies(response, token)
    return {"access_token": token, "token_type": "bearer", "user": user_dict(user)}


@app.post("/api/auth/login/json", response_model=TokenResponse)
def login_json(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    ratelimit.enforce(request, "auth", config.RATE_LIMIT_AUTH, config.RATE_LIMIT_WINDOW_SECONDS)
    user = db.query(User).filter(User.email == payload.email.strip().lower(), User.is_active == 1).first()
    if not user or not auth.verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user.last_login_at = utcnow()
    db.commit()
    audit(db, user, "account.login", user.email)
    token = auth.create_access_token(user.email, user.role)
    auth.set_auth_cookies(response, token)
    return {"access_token": token, "token_type": "bearer", "user": user_dict(user)}


@app.post("/api/auth/logout")
def logout(response: Response):
    auth.clear_auth_cookies(response)
    return {"ok": True}


@app.get("/api/auth/me")
def me(current_user: User = Depends(get_current_user)):
    return user_dict(current_user)


# -------------------------------------------------------------------- monitors


@app.get("/api/monitors")
def list_monitors(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Monitor).filter(Monitor.user_id == current_user.id).order_by(Monitor.id.desc()).all()
    return [engine.monitor_payload(db, row) for row in rows]


@app.post("/api/monitors", status_code=status.HTTP_201_CREATED)
def create_monitor(
    payload: MonitorCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    count = db.query(Monitor).filter(Monitor.user_id == current_user.id).count()
    if count >= config.MAX_MONITORS_PER_USER:
        raise HTTPException(status_code=409, detail=f"Monitor limit reached ({config.MAX_MONITORS_PER_USER})")
    try:
        ssrf.validate_url(payload.url)
    except ssrf.SSRFError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    row = Monitor(
        user_id=current_user.id,
        name=payload.name,
        url=payload.url,
        method=payload.method,
        expected_status=payload.expected_status,
        interval_seconds=payload.interval_seconds,
        timeout_seconds=payload.timeout_seconds,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    audit(db, current_user, "monitor.created", row.name, {"url": row.url, "monitor_id": row.id})
    return engine.monitor_payload(db, row)


@app.patch("/api/monitors/{monitor_id}")
def update_monitor(
    monitor_id: int,
    payload: MonitorUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = get_owned_monitor(db, current_user, monitor_id)
    changes = payload.model_dump(exclude_unset=True)
    if "url" in changes and changes["url"]:
        try:
            ssrf.validate_url(changes["url"])
        except ssrf.SSRFError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    for key, value in changes.items():
        if key == "active":
            value = 1 if value else 0
        setattr(row, key, value)
    row.updated_at = utcnow()
    db.commit()
    db.refresh(row)
    audit(db, current_user, "monitor.updated", row.name, {"monitor_id": row.id, "fields": sorted(changes)})
    return engine.monitor_payload(db, row)


@app.delete("/api/monitors/{monitor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_monitor(
    monitor_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = get_owned_monitor(db, current_user, monitor_id)
    name = row.name
    reliability.cleanup(db, row.id)
    db.query(MonitorCheck).filter(MonitorCheck.monitor_id == row.id).delete(synchronize_session=False)
    db.query(Incident).filter(Incident.monitor_id == row.id).delete(synchronize_session=False)
    db.query(LatencyAnomaly).filter(LatencyAnomaly.monitor_id == row.id).delete(synchronize_session=False)
    db.delete(row)
    db.commit()
    audit(db, current_user, "monitor.deleted", name, {"monitor_id": monitor_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/monitors/{monitor_id}/check")
async def check_monitor(
    monitor_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_check_limit(current_user)
    row = get_owned_monitor(db, current_user, monitor_id)
    result = await checker.perform_check(
        row.url,
        method=row.method,
        expected_status=row.expected_status,
        timeout=row.timeout_seconds,
    )
    outcome = engine.record_check(db, row, result, triggered_by="manual")
    audit(
        db,
        current_user,
        "monitor.checked",
        row.name,
        {"monitor_id": row.id, "ok": result["ok"], "status_code": result.get("status_code")},
    )
    return {
        "check": engine.check_payload(outcome["check"]),
        "monitor": engine.monitor_payload(db, row),
        "incident": outcome["incident"],
        "anomaly": outcome["anomaly"],
    }


@app.post("/api/monitors/check-all")
async def check_all(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enforce_check_limit(current_user)
    rows = (
        db.query(Monitor)
        .filter(Monitor.user_id == current_user.id, Monitor.active == 1)
        .order_by(Monitor.id.asc())
        .all()
    )
    if not rows:
        return {"checked": 0, "up": 0, "down": 0, "results": []}

    semaphore = asyncio.Semaphore(4)

    async def run(row: Monitor):
        async with semaphore:
            result = await checker.perform_check(
                row.url,
                method=row.method,
                expected_status=row.expected_status,
                timeout=row.timeout_seconds,
            )
        return row, result

    gathered = await asyncio.gather(*(run(row) for row in rows))
    results = []
    for row, result in gathered:
        engine.record_check(db, row, result, triggered_by="bulk")
        results.append({"monitor_id": row.id, "name": row.name, "ok": result["ok"], "status_code": result.get("status_code")})

    up = sum(1 for item in results if item["ok"])
    audit(db, current_user, "monitor.checked_all", None, {"checked": len(results), "up": up})
    return {"checked": len(results), "up": up, "down": len(results) - up, "results": results}


@app.get("/api/monitors/{monitor_id}/checks")
def monitor_checks(
    monitor_id: int,
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = get_owned_monitor(db, current_user, monitor_id)
    checks = (
        db.query(MonitorCheck)
        .filter(MonitorCheck.monitor_id == row.id)
        .order_by(MonitorCheck.id.desc())
        .limit(limit)
        .all()
    )
    return [engine.check_payload(check) for check in reversed(checks)]


@app.get("/api/monitors/{monitor_id}/summary")
def monitor_summary(
    monitor_id: int,
    hours: int = Query(24, ge=1, le=720),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = get_owned_monitor(db, current_user, monitor_id)
    return engine.monitor_payload(db, row, hours=hours)


# ---------------------------------------------------------- incidents / anomalies


@app.get("/api/incidents")
def incidents(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Incident, Monitor.name)
        .join(Monitor, Incident.monitor_id == Monitor.id)
        .filter(Monitor.user_id == current_user.id)
        .order_by(Incident.started_at.desc())
        .limit(limit)
        .all()
    )
    return [engine.incident_payload(incident, name) for incident, name in rows]


@app.get("/api/anomalies")
def anomalies(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(LatencyAnomaly, Monitor.name)
        .join(Monitor, LatencyAnomaly.monitor_id == Monitor.id)
        .filter(Monitor.user_id == current_user.id)
        .order_by(LatencyAnomaly.created_at.desc())
        .limit(limit)
        .all()
    )
    return [engine.anomaly_payload(anomaly, name) for anomaly, name in rows]


@app.get("/api/stats")
def stats(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Monitor).filter(Monitor.user_id == current_user.id).all()
    ids = [row.id for row in rows]
    since = utcnow() - timedelta(hours=24)
    checks = (
        db.query(MonitorCheck)
        .filter(MonitorCheck.monitor_id.in_(ids), MonitorCheck.checked_at >= since)
        .all()
        if ids
        else []
    )
    ok_checks = [check for check in checks if check.ok]
    latencies = [check.response_ms for check in ok_checks if check.response_ms is not None]
    latencies.sort()
    open_incidents = (
        db.query(Incident)
        .join(Monitor, Incident.monitor_id == Monitor.id)
        .filter(Monitor.user_id == current_user.id, Incident.status == "open")
        .count()
    )
    anomalies_24h = (
        db.query(LatencyAnomaly)
        .join(Monitor, LatencyAnomaly.monitor_id == Monitor.id)
        .filter(Monitor.user_id == current_user.id, LatencyAnomaly.created_at >= since)
        .count()
    )
    active = [row for row in rows if row.active]
    up = sum(1 for row in rows if row.active and row.last_ok == 1)
    down = sum(1 for row in rows if row.active and row.last_ok == 0)

    def percentile(values: Iterable[float], pct: float) -> float | None:
        ordered = list(values)
        if not ordered:
            return None
        position = (len(ordered) - 1) * (pct / 100)
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        return round(ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower), 2)

    return {
        "monitors": len(rows),
        "active_monitors": len(active),
        "up": up,
        "down": down,
        "unknown": len(active) - up - down,
        "checks_24h": len(checks),
        "uptime_ratio": round(len(ok_checks) / len(checks) * 100, 2) if checks else None,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else None,
        "p95_latency_ms": percentile(latencies, 95),
        "open_incidents": open_incidents,
        "anomalies_24h": anomalies_24h,
    }


@app.get("/api/audit")
def audit_log(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.user_id == current_user.id)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": row.id,
            "action": row.action,
            "target": row.target,
            "details": json.loads(row.details) if row.details else None,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


# ---------------------------------------------------------------- host metrics


@app.get("/api/system/current")
def system_current(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not config.ENABLE_HOST_METRICS:
        return {"enabled": False, "available": False, "metrics": None}
    metrics = monitor.collect_host_metrics()
    if metrics is None:
        return {"enabled": True, "available": False, "metrics": None}
    db.add(
        HostSnapshot(
            cpu=metrics["cpu"],
            memory=metrics["memory"],
            disk=metrics["disk"],
            network_sent=metrics["network_sent"],
            network_recv=metrics["network_recv"],
            uptime_seconds=metrics["uptime_seconds"],
        )
    )
    db.commit()
    return {"enabled": True, "available": True, "metrics": metrics}


@app.get("/api/system/history")
def system_history(
    minutes: int = Query(60, ge=1, le=10080),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not config.ENABLE_HOST_METRICS:
        return {"enabled": False, "samples": []}
    since = utcnow() - timedelta(minutes=minutes)
    rows = (
        db.query(HostSnapshot)
        .filter(HostSnapshot.timestamp >= since)
        .order_by(HostSnapshot.id.asc())
        .limit(2000)
        .all()
    )
    return {
        "enabled": True,
        "samples": [
            {
                "timestamp": row.timestamp.isoformat(),
                "cpu": row.cpu,
                "memory": row.memory,
                "disk": row.disk,
                "network_sent": row.network_sent,
                "network_recv": row.network_recv,
                "uptime_seconds": row.uptime_seconds,
            }
            for row in rows
        ],
    }


# ------------------------------------------------------- metrics / scheduled job


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request, db: Session = Depends(get_db)):
    if config.METRICS_TOKEN and not secret_matches(supplied_secret(request), config.METRICS_TOKEN):
        raise HTTPException(
            status_code=401,
            detail="Metrics token required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return PlainTextResponse(prometheus.render_metrics(db), media_type="text/plain; version=0.0.4")


@app.get("/api/cron/check")
async def cron_check(request: Request, db: Session = Depends(get_db)):
    if not config.CRON_SECRET:
        raise HTTPException(status_code=503, detail="CRON_SECRET is not configured")
    if not secret_matches(supplied_secret(request), config.CRON_SECRET):
        raise HTTPException(status_code=401, detail="Invalid cron secret")

    rows = (
        db.query(Monitor)
        .filter(Monitor.active == 1)
        .order_by(Monitor.id.asc())
        .limit(100)
        .all()
    )
    semaphore = asyncio.Semaphore(5)

    async def run(row: Monitor):
        async with semaphore:
            return await checker.perform_check(
                row.url,
                method=row.method,
                expected_status=row.expected_status,
                timeout=row.timeout_seconds,
            )

    results = await asyncio.gather(*(run(row) for row in rows))
    up = 0
    for row, result in zip(rows, results):
        engine.record_check(db, row, result, triggered_by="cron")
        up += 1 if result["ok"] else 0

    cleanup = engine.cleanup_old_data(db)
    return {
        "checked": len(rows),
        "up": up,
        "down": len(rows) - up,
        "retention": cleanup,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def auth_rate_limit(request: Request) -> None:
    ratelimit.enforce(request, "auth", config.RATE_LIMIT_AUTH, config.RATE_LIMIT_WINDOW_SECONDS)


reliability.install(app, get_db, get_current_user, enforce_check_limit, audit)
social.install(app, get_db, get_current_user, auth_rate_limit)
passkeys.install(app, get_db, get_current_user, auth_rate_limit)
