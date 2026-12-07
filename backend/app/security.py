"""Baseline security headers and CSRF protection for API responses."""
from __future__ import annotations

import hmac

from starlette.datastructures import MutableHeaders
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
BEARER_PREFIX = "bearer "


class SecurityHeadersMiddleware:
    """Attach conservative security headers to every HTTP response."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
                headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
                proto = dict(scope.get("headers") or []).get(b"x-forwarded-proto", b"")
                if scope.get("scheme") == "https" or proto.decode("latin-1").split(",")[0].strip() == "https":
                    headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            await send(message)

        await self.app(scope, receive, send_with_headers)


class CsrfMiddleware(BaseHTTPMiddleware):
    """Reject cross-origin unsafe requests and enforce a double-submit CSRF token.

    Requests authenticated with an ``Authorization: Bearer`` header are exempt
    because browsers never attach that header automatically. Cookie-authenticated
    requests must echo the CSRF cookie in ``X-CSRF-Token``.
    """

    def __init__(
        self,
        app,
        *,
        auth_cookie: str,
        csrf_cookie: str,
        allowed_origins: set[str],
        exempt_paths: set[str] | None = None,
    ):
        super().__init__(app)
        self.auth_cookie = auth_cookie
        self.csrf_cookie = csrf_cookie
        self.allowed_origins = {origin.rstrip("/") for origin in allowed_origins if origin}
        self.exempt_paths = {path.rstrip("/") for path in (exempt_paths or set())}

    async def dispatch(self, request: Request, call_next):
        if request.method not in UNSAFE_METHODS:
            return await call_next(request)

        origin = (request.headers.get("origin") or "").rstrip("/")
        if origin and origin not in self.allowed_origins and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "Cross-origin request rejected"}, status_code=403)

        path = request.url.path.rstrip("/")
        bearer = request.headers.get("authorization", "").lower().startswith(BEARER_PREFIX)
        if path in self.exempt_paths or bearer:
            return await call_next(request)

        if request.cookies.get(self.auth_cookie):
            expected = request.cookies.get(self.csrf_cookie, "")
            supplied = request.headers.get("x-csrf-token", "")
            if not expected or not supplied or not hmac.compare_digest(supplied, expected):
                return JSONResponse({"detail": "CSRF validation failed"}, status_code=403)

        return await call_next(request)
