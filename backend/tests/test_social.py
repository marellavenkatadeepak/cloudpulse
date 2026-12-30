from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app import social


@pytest.fixture
def provider(monkeypatch):
    for key in ("GOOGLE", "GITHUB"):
        monkeypatch.setenv(key + "_CLIENT_ID", "test-id")
        monkeypatch.setenv(key + "_CLIENT_SECRET", "test-only-secret" * 3)
    monkeypatch.setattr(social, "ORIGIN", "http://testserver")
    options = {"email": "demo@example.org", "verified": True, "subject": "1234"}

    def exchange(request):
        if request.method == "POST":
            assert b"code_verifier=" in request.content
            return httpx.Response(200, json={"access_token": "test-provider-token"})
        assert request.headers["Authorization"] == "Bearer test-provider-token"
        if request.url.path == "/user":
            data = {"id": options["subject"], "login": "demo"}
        elif request.url.path == "/user/emails":
            data = [{"primary": True, "verified": options["verified"], "email": options["email"]}]
        else:
            data = {"sub": options["subject"], "email": options["email"],
                    "email_verified": options["verified"], "name": "Demo"}
        return httpx.Response(200, json=data)

    real_client = httpx.Client
    monkeypatch.setattr(social.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(exchange), **kw))
    return options


def start(client, name, action="start"):
    path = f"/api/auth/{name}/{action}"
    if action == "start":
        response = client.get(path, follow_redirects=False)
        url = response.headers["location"]
    else:
        response = client.post(path, headers={"X-CSRF-Token": client.cookies[social.auth.CSRF_COOKIE]})
        url = response.json()["url"]
    assert "httponly" in response.headers["set-cookie"].lower()
    query = parse_qs(urlsplit(url).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == [f"http://testserver/api/auth/{name}/callback"]
    assert ("repo" in query["scope"][0].split()) == (action == "repositories")
    return query["state"][0]


def finish(client, name, state, code="valid"):
    result = client.get(f"/api/auth/{name}/callback", params={"state": state, "code": code}, follow_redirects=False)
    assert result.status_code == 303
    assert "token" not in result.headers["location"]
    return result.headers["location"].split("signin=")[1]


@pytest.mark.parametrize("name", ["google", "github"])
def test_login(client, provider, name):
    provider["email"] = name + "@example.org"
    assert name in client.get("/api/auth/providers").json()
    state = start(client, name)
    assert finish(client, name, state + "x") == "expired"
    assert finish(client, name, state) == "expired"
    assert finish(client, name, start(client, name), "") == "cancelled"
    provider["verified"] = False
    assert finish(client, name, start(client, name)) == "failed"
    assert client.get("/api/auth/me").status_code == 401
    provider["verified"] = True
    assert finish(client, name, start(client, name)) == "success"
    user = client.get("/api/auth/me").json()
    assert user["email"] == provider["email"]
    assert user.get("role") != "admin"
    client.cookies.clear()
    provider["email"] = "changed@example.org"
    assert finish(client, name, start(client, name)) == "success"
    assert client.get("/api/auth/me").json()["id"] == user["id"]


def test_explicit_link(client, provider):
    provider.update(subject="987654", email="existing@example.org")
    data = {"email": provider["email"], "password": "password42", "display_name": "existing"}
    user = client.post("/api/auth/register", json=data).json()["user"]
    assert finish(client, "google", start(client, "google")) == "existing"
    state = start(client, "google", "link")
    client.cookies.clear()
    assert finish(client, "google", state) == "expired"
    assert client.post("/api/auth/login/json", json={"email": data["email"], "password": data["password"]}).status_code == 200
    assert finish(client, "google", start(client, "google", "link")) == "linked"
    assert "google" in client.get("/api/auth/connections").json()
    client.cookies.clear()
    assert finish(client, "google", start(client, "google")) == "success"
    assert client.get("/api/auth/me").json()["id"] == user["id"]


def test_wrong_provider_and_csrf(client, provider):
    assert finish(client, "github", start(client, "google")) == "expired"
    assert client.get("/api/auth/unknown/start", follow_redirects=False).headers["location"].endswith("signin=unavailable")
    provider.update(email="csrf-check@example.org", subject="99999993")
    assert finish(client, "github", start(client, "github")) == "success"
    assert client.post("/api/auth/google/link").status_code == 403


def test_disabled_signup(client, provider, monkeypatch):
    monkeypatch.setattr(social.config, "REGISTRATION_ENABLED", False)
    assert finish(client, "google", start(client, "google")) == "disabled"
    assert client.get("/api/auth/me").status_code == 401


def test_firebase_google(client, monkeypatch):
    import time
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from app import firebase_google as fb

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setenv("FIREBASE_WEB_API_KEY", "public-test-config")
    monkeypatch.setattr(fb, "public_key", lambda kid: key.public_key())
    monkeypatch.setattr(social, "ORIGIN", "http://testserver")
    now = int(time.time())
    profile = {"aud": fb.PROJECT, "iss": "https://securetoken.google.com/" + fb.PROJECT,
               "sub": "uid", "iat": now, "auth_time": now, "exp": now + 600,
               "email_verified": True, "email": "fresh-google@example.org",
               "firebase": {"sign_in_provider": "google.com", "identities": {"google.com": ["123456"]}}}

    def exchange(origin=social.ORIGIN, link=False, **changes):
        token = jwt.encode({**profile, **changes}, key, algorithm="RS256", headers={"kid": "test"})
        return client.post("/api/auth/firebase", json={"idToken": token, "link": link},
                           headers={"Origin": origin, "X-CSRF-Token": client.cookies.get(social.auth.CSRF_COOKIE, "")})

    assert client.get("/api/auth/firebase").json()["projectId"] == fb.PROJECT
    assert exchange(origin="https://example.org").status_code == 403
    for invalid in ({"aud": "other"}, {"email_verified": False}, {"auth_time": now - 600},
                    {"firebase": {**profile["firebase"], "sign_in_provider": "password"}}):
        assert exchange(**invalid).status_code == 401
    assert exchange().json() == {"status": "success"}
    assert "google" in client.get("/api/auth/connections").json()
    assert exchange(link=True).json() == {"status": "linked"}
    client.cookies.clear()
    profile["firebase"]["identities"]["google.com"] = ["other"]
    assert exchange().json() == {"status": "existing"}
