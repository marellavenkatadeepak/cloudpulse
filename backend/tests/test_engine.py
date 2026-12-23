"""Unit tests for anomaly detection, percentiles and incident lifecycle."""
from __future__ import annotations

from app import config, engine
from app.db import Incident, Monitor, SessionLocal, User


def _new_monitor(db) -> Monitor:
    user = User(email="engine@example.com", display_name="Engine", hashed_password="x", role="admin")
    db.add(user)
    db.commit()
    db.refresh(user)
    monitor = Monitor(user_id=user.id, name="engine", url="https://example.com")
    db.add(monitor)
    db.commit()
    db.refresh(monitor)
    return monitor


def _result(ok: bool, latency: float = 100.0, status_code: int = 200) -> dict:
    return {
        "ok": ok,
        "status_code": status_code,
        "response_ms": latency,
        "error": None if ok else f"HTTP {status_code}",
        "redirect_count": 0,
        "final_url": "https://example.com",
    }


def test_anomaly_detected_for_large_latency():
    anomaly = engine.detect_latency_anomaly([100, 101, 99, 100, 102, 98, 101, 100], 500, min_samples=3)
    assert anomaly is not None
    assert anomaly["zscore"] > 3
    assert "standard deviations" in anomaly["reason"]


def test_anomaly_requires_enough_samples():
    assert engine.detect_latency_anomaly([100, 101], 500, min_samples=3) is None


def test_anomaly_ignores_constant_baseline():
    assert engine.detect_latency_anomaly([100] * 10, 500, min_samples=3) is None


def test_anomaly_ignores_normal_value():
    assert engine.detect_latency_anomaly([100, 102, 98, 101, 99], 101, min_samples=3) is None


def test_percentile_helper():
    assert engine._percentile([10, 20, 30, 40], 50) == 25
    assert engine._percentile([10, 20, 30, 40], 95) == 38.5
    assert engine._percentile([], 95) is None


def test_incident_opens_after_threshold_and_resolves_on_success(monkeypatch):
    monkeypatch.setattr(config, "FAILURE_THRESHOLD", 2)
    db = SessionLocal()
    try:
        monitor = _new_monitor(db)
        engine.record_check(db, monitor, _result(False, status_code=500))
        assert db.query(Incident).filter(Incident.monitor_id == monitor.id).count() == 0

        engine.record_check(db, monitor, _result(False, status_code=500))
        assert db.query(Incident).filter(Incident.monitor_id == monitor.id, Incident.status == "open").count() == 1
        assert monitor.consecutive_failures == 2

        engine.record_check(db, monitor, _result(True))
        assert db.query(Incident).filter(Incident.monitor_id == monitor.id, Incident.status == "open").count() == 0
        assert db.query(Incident).filter(Incident.monitor_id == monitor.id, Incident.status == "resolved").count() == 1
        assert monitor.consecutive_failures == 0
    finally:
        db.close()


def test_latency_anomaly_persisted_after_baseline(monkeypatch):
    monkeypatch.setattr(config, "ANOMALY_MIN_SAMPLES", 3)
    db = SessionLocal()
    try:
        monitor = _new_monitor(db)
        for latency in (100.0, 101.0, 99.0, 100.0):
            engine.record_check(db, monitor, _result(True, latency=latency))
        result = engine.record_check(db, monitor, _result(True, latency=600.0))
        assert result["anomaly"] is not None
        assert db.query(engine.LatencyAnomaly).filter(engine.LatencyAnomaly.monitor_id == monitor.id).count() >= 1
    finally:
        db.close()


def test_first_failure_skips_history_and_incident_reads(monkeypatch):
    from sqlalchemy import event

    monkeypatch.setattr(config, "FAILURE_THRESHOLD", 2)
    with SessionLocal() as db:
        monitor = _new_monitor(db)
        statements = []

        def observe(conn, cursor, sql, parameters, context, many):
            statements.append(sql.lower())

        event.listen(db.get_bind(), "before_cursor_execute", observe)
        try:
            engine.record_check(db, monitor, _result(False, status_code=503))
        finally:
            event.remove(db.get_bind(), "before_cursor_execute", observe)
        assert not any("from incidents" in sql or "order by" in sql for sql in statements)
        assert monitor.consecutive_failures == 1


def test_backfill_does_not_replace_newer_status():
    from datetime import timedelta

    with SessionLocal() as db:
        monitor = _new_monitor(db)
        db.add(engine.MonitorCheck(monitor_id=monitor.id, ok=1, response_ms=15))
        db.flush()
        db.add(engine.MonitorCheck(monitor_id=monitor.id, ok=0,
                                   checked_at=engine.utcnow() - timedelta(hours=1)))
        db.commit()
        payload = engine.monitor_payload(db, monitor)
        assert payload["status"] == "up"
        assert payload["uptime_ratio"] == 50
