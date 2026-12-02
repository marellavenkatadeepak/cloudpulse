"""Test configuration: isolated SQLite database and API client."""
from __future__ import annotations

import itertools
import os

os.environ["DATABASE_URL"] = "sqlite:///./test_cloudpulse.db"
os.environ["CLOUDPULSE_SECRET_KEY"] = "test-secret-key"
os.environ["ENABLE_HOST_METRICS"] = "0"
os.environ["ANOMALY_MIN_SAMPLES"] = "3"
os.environ["RATE_LIMIT_AUTH"] = "1000"
os.environ["RATE_LIMIT_CHECKS"] = "1000"
os.environ["CLOUDPULSE_REGISTRATION_ENABLED"] = "1"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import ratelimit  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

_counter = itertools.count(1)


@pytest.fixture(autouse=True)
def clean_state():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    ratelimit.LIMITER.reset()
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def register(client: TestClient, email: str | None = None, password: str = "supersecret1") -> dict:
    email = email or f"analyst{next(_counter)}@example.com"
    response = client.post(
        "/api/auth/register",
        json={"email": email, "display_name": "Test Analyst", "password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def create_monitor(client: TestClient, headers: dict, name: str = "Example", url: str = "https://example.com") -> dict:
    response = client.post("/api/monitors", json={"name": name, "url": url}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()
