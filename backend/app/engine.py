"""Monitoring engine: incident lifecycle, latency anomalies and payloads."""
from __future__ import annotations

import math
from datetime import timedelta
from statistics import mean, pstdev

from . import config
from .db import Incident, LatencyAnomaly, MonitorCheck, utcnow

PERCENTILES = (50, 95)


def detect_latency_anomaly(
    history: list[float],
    value: float | None,
    min_samples: int | None = None,
    z_threshold: float | None = None,
) -> dict | None:
    """Return an explanatory anomaly when a latency is far from its baseline."""
    if value is None:
        return None
    samples = [float(item) for item in history if item is not None]
    minimum = config.ANOMALY_MIN_SAMPLES if min_samples is None else min_samples
    threshold = config.ANOMALY_ZSCORE if z_threshold is None else z_threshold
    if len(samples) < minimum:
        return None
    average = mean(samples)
    deviation = pstdev(samples)
    if deviation < 0.01:
        return None
    score = abs(value - average) / deviation
    if score < threshold:
        return None
    return {
        "value": round(value, 2),
        "baseline": round(average, 2),
        "zscore": round(score, 2),
        "reason": f"Latency {value:.0f} ms is {score:.1f} standard deviations from the {average:.0f} ms baseline.",
    }


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * (percentile / 100)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return round(ordered[lower], 2)
    return round(ordered[lower] * (upper - position) + ordered[upper] * (position - lower), 2)


def record_check(db, monitor, result: dict, triggered_by: str = "manual") -> dict:
    """Persist a check, update incidents and detect latency anomalies."""
    now = utcnow()
    history = []
    if result["ok"] and result.get("response_ms") is not None:
        history = [
            row[0]
            for row in db.query(MonitorCheck.response_ms)
            .filter(
                MonitorCheck.monitor_id == monitor.id,
                MonitorCheck.ok == 1,
                MonitorCheck.response_ms.isnot(None),
            )
            .order_by(MonitorCheck.checked_at.desc(), MonitorCheck.id.desc())
            .limit(30)
            .all()
        ]

    check = MonitorCheck(
        monitor_id=monitor.id,
        ok=1 if result["ok"] else 0,
        status_code=result.get("status_code"),
        response_ms=result.get("response_ms"),
        error=result.get("error"),
        redirect_count=result.get("redirect_count", 0),
        final_url=result.get("final_url"),
        triggered_by=triggered_by,
        checked_at=now,
    )
    db.add(check)

    monitor.last_checked_at = now
    monitor.last_ok = 1 if result["ok"] else 0
    monitor.last_status_code = result.get("status_code")
    monitor.last_response_ms = result.get("response_ms")

    incident_event = None
    anomaly_event = None

    if result["ok"]:
        monitor.consecutive_failures = 0
        open_incident = (
            db.query(Incident)
            .filter(Incident.monitor_id == monitor.id, Incident.status == "open")
            .first()
        )
        if open_incident:
            open_incident.status = "resolved"
            open_incident.resolved_at = now
            incident_event = {"action": "resolved", "incident_id": open_incident.id}

        anomaly = detect_latency_anomaly(history, result.get("response_ms"))
        if anomaly:
            row = LatencyAnomaly(monitor_id=monitor.id, created_at=now, **anomaly)
            db.add(row)
            db.flush()
            anomaly_event = {"id": row.id, "monitor_id": monitor.id, **anomaly, "created_at": now.isoformat()}
    else:
        monitor.consecutive_failures = (monitor.consecutive_failures or 0) + 1
        if monitor.consecutive_failures >= config.FAILURE_THRESHOLD:
            open_incident = (
                db.query(Incident)
                .filter(Incident.monitor_id == monitor.id, Incident.status == "open")
                .first()
            )
            cause = result.get("error") or "Check failed"
            if open_incident:
                open_incident.failure_count = monitor.consecutive_failures
                open_incident.cause = cause
            else:
                incident = Incident(
                    monitor_id=monitor.id,
                    status="open",
                    cause=cause,
                    failure_count=monitor.consecutive_failures,
                    started_at=now,
                )
                db.add(incident)
                db.flush()
                incident_event = {"action": "opened", "incident_id": incident.id}

    db.commit()
    db.refresh(check)
    return {"check": check, "incident": incident_event, "anomaly": anomaly_event}


def monitor_payload(db, monitor, hours: int = 24) -> dict:
    since = utcnow() - timedelta(hours=hours)
    checks = (
        db.query(MonitorCheck)
        .filter(MonitorCheck.monitor_id == monitor.id, MonitorCheck.checked_at >= since)
        .order_by(MonitorCheck.checked_at.desc(), MonitorCheck.id.desc())
        .limit(2000)
        .all()
    )
    total = len(checks)
    successes = [check for check in checks if check.ok]
    latencies = [check.response_ms for check in successes if check.response_ms is not None]
    last = checks[0] if checks else None
    open_incident = (
        db.query(Incident)
        .filter(Incident.monitor_id == monitor.id, Incident.status == "open")
        .first()
    )

    return {
        "id": monitor.id,
        "name": monitor.name,
        "url": monitor.url,
        "method": monitor.method,
        "expected_status": monitor.expected_status,
        "interval_seconds": monitor.interval_seconds,
        "timeout_seconds": monitor.timeout_seconds,
        "active": bool(monitor.active),
        "status": "unknown" if last is None else ("up" if last.ok else "down"),
        "uptime_ratio": round(len(successes) / total * 100, 2) if total else None,
        "checks": total,
        "successes": len(successes),
        "avg_latency_ms": round(mean(latencies), 2) if latencies else None,
        "p50_latency_ms": _percentile(latencies, 50),
        "p95_latency_ms": _percentile(latencies, 95),
        "last_checked_at": last.checked_at.isoformat() if last else None,
        "last_status_code": monitor.last_status_code,
        "last_response_ms": monitor.last_response_ms,
        "last_error": last.error if last is not None and not last.ok else None,
        "consecutive_failures": monitor.consecutive_failures or 0,
        "open_incident": incident_payload(open_incident) if open_incident else None,
        "created_at": monitor.created_at.isoformat(),
    }


def check_payload(check: MonitorCheck) -> dict:
    return {
        "id": check.id,
        "ok": bool(check.ok),
        "status_code": check.status_code,
        "response_ms": check.response_ms,
        "error": check.error,
        "redirect_count": check.redirect_count,
        "final_url": check.final_url,
        "triggered_by": check.triggered_by,
        "checked_at": check.checked_at.isoformat(),
    }


def incident_payload(incident: Incident, monitor_name: str | None = None) -> dict:
    return {
        "id": incident.id,
        "monitor_id": incident.monitor_id,
        "monitor": monitor_name,
        "status": incident.status,
        "cause": incident.cause,
        "failure_count": incident.failure_count,
        "started_at": incident.started_at.isoformat(),
        "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
    }


def anomaly_payload(anomaly: LatencyAnomaly, monitor_name: str | None = None) -> dict:
    return {
        "id": anomaly.id,
        "monitor_id": anomaly.monitor_id,
        "monitor": monitor_name,
        "value": anomaly.value,
        "baseline": anomaly.baseline,
        "zscore": anomaly.zscore,
        "reason": anomaly.reason,
        "created_at": anomaly.created_at.isoformat(),
    }


def cleanup_old_data(db) -> dict:
    cutoff = utcnow() - timedelta(days=config.RETENTION_DAYS)
    checks = (
        db.query(MonitorCheck)
        .filter(MonitorCheck.checked_at < cutoff)
        .delete(synchronize_session=False)
    )
    anomalies = (
        db.query(LatencyAnomaly)
        .filter(LatencyAnomaly.created_at < cutoff)
        .delete(synchronize_session=False)
    )
    incidents = (
        db.query(Incident)
        .filter(Incident.status == "resolved", Incident.resolved_at < cutoff)
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"checks_deleted": checks, "anomalies_deleted": anomalies, "incidents_deleted": incidents}
