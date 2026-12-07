"""API integration tests: auth, monitors, checks, incidents, metrics and cron."""
from __future__ import annotations

import ipaddress

import pytest

import app.main as main_module
from app import config, ssrf
from conftest import auth_headers, create_monitor, register

PUBLIC = (ipaddress.ip_address("93.184.216.34"),)


@pytest.fixture
def public_dns(monkeypatch):
    monkeypatch.setattr(ssrf, "resolve_host", lambda hostname, port: PUBLIC)


def fake_check(status: int = 200, latency: float = 120.0, ok: bool | None = None, error: str | None = None):
    async def _fake(url, method="GET", expected_status=200, timeout=10.0, max_redirects=None):
        succeeded = (status == expected_status) if ok is None else ok
        return {
            "ok": succeeded,
            "status_code": status,
            "response_ms": latency,
            "error": error if error is not None else (None if succeeded else f"HTTP {status}"),
            "redirect_count": 0,
            "final_url": url,
        }

    return _fake


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "cloudpulse-api"


def test_protected_endpoints_require_auth(client):
    assert client.get("/api/monitors").status_code == 401
    assert client.get("/api/stats").status_code == 401
    assert client.get("/api/incidents").status_code == 401
    assert client.get("/api/system/current").status_code == 401


def test_register_login_and_me(client):
    result = register(client, email="first@example.com")
    assert result["user"]["role"] == "admin"
    headers = auth_headers(result["access_token"])

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "first@example.com"

    login = client.post("/api/auth/login/json", json={"email": "first@example.com", "password": "supersecret1"})
    assert login.status_code == 200
    assert login.json()["user"]["email"] == "first@example.com"

    bad = client.post("/api/auth/login/json", json={"email": "first@example.com", "password": "wrong-password"})
    assert bad.status_code == 401


def test_duplicate_registration_rejected(client):
    register(client, email="dupe@example.com")
    second = client.post(
        "/api/auth/register",
        json={"email": "dupe@example.com", "display_name": "Second", "password": "supersecret1"},
    )
    assert second.status_code == 409


def test_registration_can_be_disabled(client, monkeypatch):
    monkeypatch.setattr(config, "REGISTRATION_ENABLED", False)
    response = client.post(
        "/api/auth/register",
        json={"email": "closed@example.com", "display_name": "Closed", "password": "supersecret1"},
    )
    assert response.status_code == 403


def test_private_targets_are_rejected_on_create(client):
    headers = auth_headers(register(client)["access_token"])
    for url in ("http://127.0.0.1/", "http://192.168.1.1/", "http://169.254.169.254/"):
        response = client.post("/api/monitors", json={"name": "Internal", "url": url}, headers=headers)
        assert response.status_code == 422, url


def test_monitor_crud(client, public_dns):
    headers = auth_headers(register(client)["access_token"])
    monitor = create_monitor(client, headers, name="Example", url="example.com")
    assert monitor["url"] == "https://example.com"
    assert monitor["status"] == "unknown"

    listed = client.get("/api/monitors", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    updated = client.patch(f"/api/monitors/{monitor['id']}", json={"name": "Renamed", "active": False}, headers=headers)
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed"
    assert updated.json()["active"] is False

    deleted = client.delete(f"/api/monitors/{monitor['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get("/api/monitors", headers=headers).json() == []


def test_monitor_ownership_is_enforced(client, public_dns):
    first = auth_headers(register(client, email="owner@example.com")["access_token"])
    second = auth_headers(register(client, email="other@example.com")["access_token"])
    monitor = create_monitor(client, first)
    assert client.patch(f"/api/monitors/{monitor['id']}", json={"name": "Hijack"}, headers=second).status_code == 404
    assert client.delete(f"/api/monitors/{monitor['id']}", headers=second).status_code == 404


def test_successful_check_updates_dashboard(client, public_dns, monkeypatch):
    headers = auth_headers(register(client)["access_token"])
    monitor = create_monitor(client, headers)
    monkeypatch.setattr(main_module.checker, "perform_check", fake_check(status=200, latency=87.5))

    response = client.post(f"/api/monitors/{monitor['id']}/check", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["check"]["ok"] is True
    assert body["check"]["response_ms"] == 87.5
    assert body["monitor"]["status"] == "up"
    assert body["monitor"]["uptime_ratio"] == 100.0

    checks = client.get(f"/api/monitors/{monitor['id']}/checks", headers=headers).json()
    assert len(checks) == 1

    stats = client.get("/api/stats", headers=headers).json()
    assert stats["monitors"] == 1
    assert stats["up"] == 1
    assert stats["checks_24h"] == 1
    assert stats["avg_latency_ms"] == 87.5


def test_incident_opens_and_resolves(client, public_dns, monkeypatch):
    headers = auth_headers(register(client)["access_token"])
    monitor = create_monitor(client, headers)
    monkeypatch.setattr(config, "FAILURE_THRESHOLD", 2)
    state = {"ok": False, "status": 503, "latency": 20.0}

    async def run(url, method="GET", expected_status=200, timeout=10.0, max_redirects=None):
        return {
            "ok": state["ok"],
            "status_code": state["status"],
            "response_ms": state["latency"],
            "error": None if state["ok"] else "Service unavailable",
            "redirect_count": 0,
            "final_url": url,
        }

    monkeypatch.setattr(main_module.checker, "perform_check", run)

    client.post(f"/api/monitors/{monitor['id']}/check", headers=headers)
    assert client.get("/api/incidents", headers=headers).json() == []

    client.post(f"/api/monitors/{monitor['id']}/check", headers=headers)
    incidents = client.get("/api/incidents", headers=headers).json()
    assert len(incidents) == 1
    assert incidents[0]["status"] == "open"
    assert incidents[0]["failure_count"] == 2

    state.update(ok=True, status=200, latency=40.0)
    client.post(f"/api/monitors/{monitor['id']}/check", headers=headers)
    incidents = client.get("/api/incidents", headers=headers).json()
    assert incidents[0]["status"] == "resolved"
    assert incidents[0]["resolved_at"] is not None


def test_latency_anomaly_recorded(client, public_dns, monkeypatch):
    headers = auth_headers(register(client)["access_token"])
    monitor = create_monitor(client, headers)
    monkeypatch.setattr(config, "ANOMALY_MIN_SAMPLES", 3)
    monkeypatch.setattr(config, "ANOMALY_ZSCORE", 3)
    state = {"latency": 100.0}

    async def run(url, method="GET", expected_status=200, timeout=10.0, max_redirects=None):
        return {
            "ok": True,
            "status_code": 200,
            "response_ms": state["latency"],
            "error": None,
            "redirect_count": 0,
            "final_url": url,
        }

    monkeypatch.setattr(main_module.checker, "perform_check", run)

    for latency in (100.0, 101.0, 99.0, 100.0):
        state["latency"] = latency
        client.post(f"/api/monitors/{monitor['id']}/check", headers=headers)

    state["latency"] = 800.0
    response = client.post(f"/api/monitors/{monitor['id']}/check", headers=headers)
    assert response.status_code == 200
    assert response.json()["anomaly"] is not None

    anomalies = client.get("/api/anomalies", headers=headers).json()
    assert len(anomalies) >= 1
    assert anomalies[0]["zscore"] > 3


def test_check_all_runs_each_monitor(client, public_dns, monkeypatch):
    headers = auth_headers(register(client)["access_token"])
    create_monitor(client, headers, name="One", url="https://one.example.com")
    create_monitor(client, headers, name="Two", url="https://two.example.com")
    monkeypatch.setattr(main_module.checker, "perform_check", fake_check(status=200))

    response = client.post("/api/monitors/check-all", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["checked"] == 2
    assert body["up"] == 2


def test_check_rate_limit(client, public_dns, monkeypatch):
    headers = auth_headers(register(client)["access_token"])
    monitor = create_monitor(client, headers)
    monkeypatch.setattr(config, "RATE_LIMIT_CHECKS", 1)
    main_module.ratelimit.LIMITER.reset()
    monkeypatch.setattr(main_module.checker, "perform_check", fake_check(status=200))

    assert client.post(f"/api/monitors/{monitor['id']}/check", headers=headers).status_code == 200
    limited = client.post(f"/api/monitors/{monitor['id']}/check", headers=headers)
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


def test_prometheus_metrics(client, public_dns, monkeypatch):
    headers = auth_headers(register(client)["access_token"])
    create_monitor(client, headers, name="Prom Target", url="https://prom.example.com")
    monkeypatch.setattr(main_module.checker, "perform_check", fake_check(status=200))
    monitor_id = client.get("/api/monitors", headers=headers).json()[0]["id"]
    client.post(f"/api/monitors/{monitor_id}/check", headers=headers)

    response = client.get("/metrics")
    assert response.status_code == 200
    body = response.text
    assert "cloudpulse_monitor_up" in body
    assert "cloudpulse_monitors_total 1" in body
    assert 'monitor="Prom Target"' in body


def test_metrics_token_protection(client, monkeypatch):
    monkeypatch.setattr(config, "METRICS_TOKEN", "metrics-secret")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer metrics-secret"}).status_code == 200


def test_cron_endpoint_requires_secret(client, public_dns, monkeypatch):
    headers = auth_headers(register(client)["access_token"])
    create_monitor(client, headers)
    monkeypatch.setattr(config, "CRON_SECRET", "cron-secret")
    monkeypatch.setattr(main_module.checker, "perform_check", fake_check(status=200))

    assert client.get("/api/cron/check").status_code == 401
    response = client.get("/api/cron/check", headers={"Authorization": "Bearer cron-secret"})
    assert response.status_code == 200
    assert response.json()["checked"] == 1
    assert response.json()["up"] == 1


def test_audit_log_records_activity(client, public_dns):
    headers = auth_headers(register(client)["access_token"])
    create_monitor(client, headers)
    entries = client.get("/api/audit", headers=headers).json()
    actions = {entry["action"] for entry in entries}
    assert "account.registered" in actions
    assert "monitor.created" in actions


def test_host_metrics_disabled_by_environment(client):
    headers = auth_headers(register(client)["access_token"])
    response = client.get("/api/system/current", headers=headers)
    assert response.status_code == 200
    assert response.json()["enabled"] is False


def test_security_headers_are_set(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"


def test_login_sets_httponly_cookies_and_cookie_auth_works(client):
    register(client, "cookie@example.com")
    client.cookies.clear()

    response = client.post("/api/auth/login/json", json={"email": "cookie@example.com", "password": "supersecret1"})
    assert response.status_code == 200
    set_cookie = " ".join(response.headers.get_list("set-cookie"))
    assert "cloudpulse_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "cloudpulse_csrf=" in set_cookie

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "cookie@example.com"


def test_cookie_mutations_require_csrf_header(client):
    register(client, "csrf@example.com")
    blocked = client.post("/api/auth/logout")
    assert blocked.status_code == 403
    assert "CSRF" in blocked.json()["detail"]

    csrf = client.cookies.get("cloudpulse_csrf")
    assert csrf
    ok = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert ok.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_cross_origin_writes_are_rejected(client):
    response = client.post(
        "/api/auth/login/json",
        json={"email": "nobody@example.com", "password": "wrong-password"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_rate_limiter_counters_are_shared_across_instances(client):
    from app import ratelimit
    from app.db import engine as db_engine

    ratelimit.LIMITER.reset()
    first = ratelimit.RateLimiter()
    second = ratelimit.RateLimiter()
    first.configure(db_engine)
    second.configure(db_engine)
    key = "shared:counter"
    assert first.allow(key, 2, 60) == (True, 0)
    assert second.allow(key, 2, 60) == (True, 0)
    allowed, retry_after = first.allow(key, 2, 60)
    assert allowed is False
    assert retry_after >= 1
    ratelimit.LIMITER.reset()
