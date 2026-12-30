"""First-party OAuth code flow. Provider tokens are discarded after profile lookup."""
import base64
import hashlib
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import HTTPException, Depends, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import auth, firebase_google
from .db import Base, User
from . import config

ORIGIN = os.getenv("OAUTH_ORIGIN", "https://cloudpulse-inky.vercel.app").rstrip("/")
PROVIDERS = {
    "google": ("https://accounts.google.com/o/oauth2/v2/auth",
               "https://oauth2.googleapis.com/token", "openid email profile"),
    "github": ("https://github.com/login/oauth/authorize",
               "https://github.com/login/oauth/access_token", "read:user user:email"),
}
COOKIE = auth.ACCESS_COOKIE + "_oauth"
NO_CACHE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


class Identity(Base):
    __tablename__ = "oauth_identities"
    provider = Column(String(12), primary_key=True)
    subject = Column(String(255), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "provider"),)


def credentials(provider):
    if provider not in PROVIDERS:
        return None
    prefix = provider.upper()
    client = os.getenv(prefix + "_CLIENT_ID", "").strip()
    secret = os.getenv(prefix + "_CLIENT_SECRET", "").strip()
    return (client, secret) if client and secret else None


def callback_url(provider):
    return f"{ORIGIN}/api/auth/{provider}/callback"


def finish(status):
    response = RedirectResponse(f"{ORIGIN}/?signin={status}", status_code=303, headers=NO_CACHE)
    response.delete_cookie(COOKIE, path="/api/auth", secure=auth.cookie_secure(), httponly=True)
    return response


def begin(provider, request, linking=False):
    pair = credentials(provider)
    if not pair:
        return JSONResponse({"detail": "Provider unavailable"}, 503) if linking else finish("unavailable")
    client, secret = pair
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(32)
    flow = {"state": state, "verifier": verifier, "aud": callback_url(provider), "exp": int(time.time()) + 600}
    if linking:
        session = request.cookies.get(auth.ACCESS_COOKIE)
        if not session:
            return JSONResponse({"detail": "Sign in again"}, 401)
        flow["session"] = hashlib.sha256(session.encode()).hexdigest()
    url, _, scope = PROVIDERS[provider]
    target = url + "?" + urlencode(dict(client_id=client, redirect_uri=callback_url(provider),
        response_type="code", scope=scope, state=state, code_challenge=challenge, code_challenge_method="S256"))
    response = JSONResponse({"url": target}, headers=NO_CACHE) if linking else RedirectResponse(target, 303, headers=NO_CACHE)
    response.set_cookie(COOKIE, jwt.encode(flow, secret, algorithm="HS256"), max_age=600,
                        httponly=True, secure=auth.cookie_secure(), samesite="lax", path="/api/auth")
    return response


def profile(provider, pair, code, verifier):
    with httpx.Client(timeout=10, headers={"Accept": "application/json"}) as client:
        token = client.post(PROVIDERS[provider][1], data={
            "client_id": pair[0], "client_secret": pair[1], "code": code,
            "redirect_uri": callback_url(provider), "grant_type": "authorization_code",
            "code_verifier": verifier,
        }).raise_for_status().json()["access_token"]
        if not token:
            raise ValueError("No access token")
        client.headers["Authorization"] = f"Bearer {token}"
        if provider == "google":
            user = client.get("https://openidconnect.googleapis.com/v1/userinfo").raise_for_status().json()
            if user.get("email_verified") is not True:
                raise ValueError("Email unverified")
            subject, email, name = user["sub"], user["email"], user.get("name")
        else:
            user = client.get("https://api.github.com/user").raise_for_status().json()
            emails = client.get("https://api.github.com/user/emails").raise_for_status().json()
            email = next((e["email"] for e in emails if e.get("verified") is True and e.get("primary") is True), "")
            subject, name = user["id"], user.get("login")
        if not subject or len(str(subject)) > 255 or not email or "@" not in email or len(email) > 255:
            raise ValueError("Incomplete identity")
        return str(subject), email.strip().lower(), (name or email.split("@")[0])[:100]


def install(app, get_db, current_user, rate_limit):
    @app.get("/api/auth/providers")
    def providers(response: Response):
        response.headers.update(NO_CACHE)
        return [p for p in PROVIDERS if credentials(p) or (p == "google" and firebase_google.config())]

    @app.get("/api/auth/connections")
    def connections(user: User = Depends(current_user), db: Session = Depends(get_db)):
        return [row.provider for row in db.query(Identity).filter_by(user_id=user.id)]

    @app.get("/api/auth/{provider}/start", dependencies=[Depends(rate_limit)])
    def start(provider: str, request: Request):
        return begin(provider, request)

    @app.post("/api/auth/{provider}/link", dependencies=[Depends(rate_limit), Depends(current_user)])
    def link(provider: str, request: Request):
        return begin(provider, request, True)

    @app.get("/api/auth/{provider}/callback", dependencies=[Depends(rate_limit)])
    def callback(provider: str, request: Request, state: str = "", code: str = "",
                 db: Session = Depends(get_db)):
        pair = credentials(provider)
        if not pair:
            return finish("unavailable")
        try:
            flow = jwt.decode(request.cookies.get(COOKIE, ""), pair[1], algorithms=["HS256"],
                              audience=callback_url(provider), options={"require": ["exp", "aud"]})
            if not secrets.compare_digest(state.encode(), flow["state"].encode()):
                return finish("expired")
            if not code:
                return finish("cancelled")
            linking = "session" in flow
            session = request.cookies.get(auth.ACCESS_COOKIE, "")
            if linking and (not session or not secrets.compare_digest(
                    flow["session"], hashlib.sha256(session.encode()).hexdigest())):
                return finish("expired")
            subject, email, name = profile(provider, pair, code, flow["verifier"])
        except jwt.PyJWTError:
            return finish("expired")
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return finish("failed")

        return complete(provider, subject, email, name, linking, request, db, finish)

    @app.get("/api/auth/firebase")
    def firebase_config():
        return JSONResponse(firebase_google.config(), headers=NO_CACHE)

    @app.post("/api/auth/firebase", dependencies=[Depends(rate_limit)])
    def firebase_login(request: Request, payload: dict, db: Session = Depends(get_db)):
        if not firebase_google.config() or request.headers.get("origin") != ORIGIN:
            raise HTTPException(403, "Google sign-in unavailable")
        token = payload.get("idToken")
        linking = payload.get("link", False)
        if not isinstance(token, str) or len(token) > 16384 or type(linking) is not bool:
            raise HTTPException(400, "Invalid sign-in request")
        if linking and not request.cookies.get(auth.ACCESS_COOKIE):
            raise HTTPException(401, "Sign in again")
        try:
            subject, email, name = firebase_google.verify(token)
        except (jwt.PyJWTError, ValueError, KeyError, TypeError, AttributeError, IndexError, httpx.HTTPError):
            raise HTTPException(401, "Invalid Google sign-in") from None

        def result(status):
            return JSONResponse({"status": status}, headers=NO_CACHE)

        return complete("google", subject, email, name, linking, request, db, result)

    def complete(provider, subject, email, name, linking, request, db, respond):
        identity = db.get(Identity, (provider, subject))
        try:
            if linking:
                try:
                    user = current_user(request=request, token=None, db=db)
                except HTTPException:
                    return respond("expired")
                if identity and identity.user_id != user.id:
                    return respond("conflict")
            elif identity:
                user = db.get(User, identity.user_id)
            else:
                if db.query(User).filter(func.lower(User.email) == email).first():
                    return respond("existing")
                if not (config.REGISTRATION_ENABLED):
                    return respond("disabled")
                user = User(email=email, display_name=name, role="analyst",
                            hashed_password=auth.hash_password(secrets.token_urlsafe(32)))
                db.add(user)
                db.flush()
            if not user or not getattr(user, "is_active", True):
                return respond("disabled")
            if not identity:
                db.add(Identity(provider=provider, subject=subject, user_id=user.id))
            if not linking:
                from datetime import datetime, timezone
                user.last_login_at = datetime.now(timezone.utc)
            db.commit()
        except IntegrityError:
            db.rollback()
            return respond("conflict")
        if linking:
            return respond("linked")
        response = respond("success")
        auth.set_auth_cookies(response, auth.create_access_token(user.email, user.role))
        return response
