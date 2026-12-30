"""Passkey flows must be scoped to the origin, purpose, browser and account."""
import secrets
from datetime import timedelta

import pytest
from app import auth, passkeys
from app.passkeys import Passkey
from app.db import SessionLocal


BASE = "/api/auth/passkeys"
ORIGIN = "http://localhost:5173"


@pytest.fixture(autouse=True)
def local_origin(monkeypatch):
    monkeypatch.setattr(passkeys, "ORIGIN", ORIGIN)
    monkeypatch.setattr(passkeys, "RP_ID", "localhost")


def signup(client):
    name = "pk-" + secrets.token_hex(5)
    data = {"email": name + "@example.org", "display_name": name, "password": "example-password"}
    return client.post("/api/auth/register", json=data).json()["user"]


def headers(client):
    return {"Origin": ORIGIN, "X-CSRF-Token": client.cookies[auth.CSRF_COOKIE]}


def test_passkey_options(client):
    assert client.get(BASE).status_code == 401
    assert client.post(BASE + "/register/options", headers={"Origin": ORIGIN}).status_code == 401
    assert client.post(BASE + "/login/options", headers={"Origin": "https://other.example"}).status_code == 403
    res = client.post(BASE + "/login/options", headers={"Origin": ORIGIN})
    assert res.status_code == 200
    assert res.json()["rpId"] == "localhost"
    assert res.json()["userVerification"] == "required"
    assert not res.json().get("allowCredentials")
    assert "httponly" in res.headers["set-cookie"].lower()
    assert "no-store" in res.headers["cache-control"]
    assert client.post(BASE + "/login/verify", json={}, headers={"Origin": ORIGIN}).status_code == 401
    assert client.post(BASE + "/login/verify", json={}, headers={"Origin": ORIGIN}).status_code == 400


def test_passkey_enrollment_requires_recent_session_and_csrf(client):
    user = signup(client)
    assert client.post(BASE + "/register/options", headers={"Origin": ORIGIN}).status_code == 403
    options = client.post(BASE + "/register/options", headers=headers(client)).json()
    assert options["user"]["name"] == user["email"]
    assert options["authenticatorSelection"]["residentKey"] == "required"
    assert options["authenticatorSelection"]["userVerification"] == "required"
    assert client.post(BASE + "/login/verify", json={}, headers=headers(client)).status_code == 400
    client.post(BASE + "/register/options", headers=headers(client))
    rejected = client.post(BASE + "/register/verify", json={"credential": {}}, headers=headers(client))
    assert rejected.status_code == 400
    assert client.get(BASE).json() == []
    from datetime import datetime, timezone
    import jwt
    now = datetime.now(timezone.utc)
    old = jwt.encode({"sub": user["email"], "iat": now - timedelta(hours=1),
                      "exp": now + timedelta(hours=1)}, auth.SECRET_KEY, algorithm="HS256")
    client.cookies.delete(auth.ACCESS_COOKIE)
    client.cookies.set(auth.ACCESS_COOKIE, old)
    assert client.post(BASE + "/register/options", headers=headers(client)).status_code == 403


def test_passkey_ownership(client):
    first = signup(client)
    with SessionLocal() as db:
        key = Passkey(user_id=first["id"], credential_id=secrets.token_bytes(32), public_key=b"test",
                      handle=secrets.token_bytes(32), counter=0, label="Primary", created=1)
        db.add(key)
        db.commit()
        key_id = key.id
    assert client.get(BASE).json() == [{"id": key_id, "label": "Primary", "created": 1, "lastUsed": None}]
    assert client.post(BASE + "/register/options", headers=headers(client)).json()["excludeCredentials"]
    client.cookies.clear()
    signup(client)
    assert client.get(BASE).json() == []
    assert client.delete(f"{BASE}/{key_id}", headers=headers(client)).status_code == 404
