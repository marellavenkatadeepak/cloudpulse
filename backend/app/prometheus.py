"""Prometheus text exposition for CloudPulse."""
from __future__ import annotations

from datetime import timedelta

from .db import Incident, LatencyAnomaly, Monitor, MonitorCheck, utcnow


def _escape(value: object) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render_metrics(db) -> str:
    since = utcnow() - timedelta(hours=24)
    monitors = db.query(Monitor).order_by(Monitor.id.asc()).all()
    lines: list[str] = [
        "# HELP cloudpulse_monitor_up Whether the last check succeeded (1) or failed (0).",
        "# TYPE cloudpulse_monitor_up gauge",
    ]

    for monitor in monitors:
        label = f'monitor="{_escape(monitor.name)}",monitor_id="{monitor.id}"'
        lines.append(f"cloudpulse_monitor_up{{{label}}} {1 if monitor.last_ok else 0}")

    lines.extend(
        [
            "# HELP cloudpulse_monitor_uptime_ratio Successful checks divided by total checks over 24h.",
            "# TYPE cloudpulse_monitor_uptime_ratio gauge",
        ]
    )
    uptime: dict[int, float] = {}
    for monitor in monitors:
        checks = (
            db.query(MonitorCheck)
            .filter(MonitorCheck.monitor_id == monitor.id, MonitorCheck.checked_at >= since)
            .all()
        )
        total = len(checks)
        ok = sum(1 for check in checks if check.ok)
        ratio = (ok / total) if total else 0.0
        uptime[monitor.id] = ratio
        label = f'monitor="{_escape(monitor.name)}",monitor_id="{monitor.id}"'
        lines.append(f"cloudpulse_monitor_uptime_ratio{{{label}}} {ratio:.4f}")

    lines.extend(
        [
            "# HELP cloudpulse_monitor_latency_ms Last observed response time in milliseconds.",
            "# TYPE cloudpulse_monitor_latency_ms gauge",
        ]
    )
    for monitor in monitors:
        label = f'monitor="{_escape(monitor.name)}",monitor_id="{monitor.id}"'
        lines.append(f"cloudpulse_monitor_latency_ms{{{label}}} {monitor.last_response_ms or 0:.2f}")

    open_incidents = db.query(Incident).filter(Incident.status == "open").count()
    anomalies_24h = db.query(LatencyAnomaly).filter(LatencyAnomaly.created_at >= since).count()
    total_checks = db.query(MonitorCheck).count()

    lines.extend(
        [
            "# HELP cloudpulse_monitors_total Number of configured monitors.",
            "# TYPE cloudpulse_monitors_total gauge",
            f"cloudpulse_monitors_total {len(monitors)}",
            "# HELP cloudpulse_open_incidents Number of unresolved incidents.",
            "# TYPE cloudpulse_open_incidents gauge",
            f"cloudpulse_open_incidents {open_incidents}",
            "# HELP cloudpulse_anomalies_24h Latency anomalies recorded in the last 24 hours.",
            "# TYPE cloudpulse_anomalies_24h gauge",
            f"cloudpulse_anomalies_24h {anomalies_24h}",
            "# HELP cloudpulse_checks_total Lifetime checks recorded.",
            "# TYPE cloudpulse_checks_total counter",
            f"cloudpulse_checks_total {total_checks}",
        ]
    )
    return "\n".join(lines) + "\n"
