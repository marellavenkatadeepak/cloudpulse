"""Exchange a fresh Google login from this app's Firebase project only."""
import os
import time

import httpx
import jwt
from cryptography import x509

PROJECT = "cloudpulse-25ee4"
CERT_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
_cache = (0, {})


def config():
    key = os.getenv("FIREBASE_WEB_API_KEY", "").strip()
    if key:
        return {"apiKey": key, "authDomain": PROJECT + ".firebaseapp.com", "projectId": PROJECT}


def public_key(kid):
    global _cache
    until, keys = _cache
    if time.monotonic() >= until:
        response = httpx.get(CERT_URL, timeout=6).raise_for_status()
        keys = {k: x509.load_pem_x509_certificate(v.encode()).public_key()
                for k, v in response.json().items()}
        ttl = next((int(s.split("=")[1]) for s in response.headers.get("cache-control", "").split(",")
                    if s.strip().startswith("max-age=")), 300)
        _cache = time.monotonic() + min(ttl, 3600), keys
    return keys[kid]


def verify(token):
    header = jwt.get_unverified_header(token)
    if header.get("alg") != "RS256":
        raise ValueError("Invalid algorithm")
    claims = jwt.decode(token, public_key(header["kid"]), algorithms=["RS256"],
                        audience=PROJECT, issuer="https://securetoken.google.com/" + PROJECT,
                        options={"require": ["exp", "iat", "auth_time", "sub"], "strict_aud": True})
    firebase = claims["firebase"]
    email = claims["email"].strip().lower()
    subject = firebase["identities"]["google.com"][0]
    if (firebase["sign_in_provider"] != "google.com" or claims.get("email_verified") is not True
            or not 0 <= time.time() - claims["auth_time"] <= 300
            or not isinstance(claims["sub"], str) or not 1 <= len(claims["sub"]) <= 128
            or not isinstance(subject, str) or not 1 <= len(subject) <= 255
            or "@" not in email or len(email) > 255):
        raise ValueError("Invalid Google identity")
    return subject, email, (claims.get("name") or "")[:80]
