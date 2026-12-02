"""Optional host metrics collector for local / agent deployments."""
from __future__ import annotations

import time
from datetime import datetime, timezone

try:  # psutil is optional so the API can still run in minimal environments.
    import psutil
except ImportError:  # pragma: no cover - exercised only without psutil
    psutil = None  # type: ignore[assignment]

_BOOT_TIME = psutil.boot_time() if psutil else None


def available() -> bool:
    return psutil is not None


def collect_host_metrics() -> dict | None:
    if psutil is None:
        return None
    try:
        net = psutil.net_io_counters()
        disk = psutil.disk_usage("/")
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "cpu": round(psutil.cpu_percent(interval=0.15), 2),
            "memory": round(psutil.virtual_memory().percent, 2),
            "disk": round(disk.percent, 2),
            "network_sent": round(net.bytes_sent / (1024 * 1024), 3),
            "network_recv": round(net.bytes_recv / (1024 * 1024), 3),
            "uptime_seconds": max(0.0, time.time() - (_BOOT_TIME or time.time())),
        }
    except Exception:  # noqa: BLE001 - host counters are best effort
        return None
