"""Discoverable WebAuthn credentials. The browser retains the private key."""
import hashlib
import json
import secrets
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import BigInteger, Column, ForeignKey, Integer, LargeBinary, String, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from webauthn import (
    generate_authentication_options, generate_registration_options, options_to_json,
    verify_authentication_response, verify_registration_response,
)
from webauthn.helpers import parse_authentication_credential_json
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
    ResidentKeyRequirement, UserVerificationRequirement,
)

from . import auth
from .db import Base, User
from .social import ORIGIN

RP_NAME = "CloudPulse"
RP_ID = urlsplit(ORIGIN).hostname
PREFIX = "/api/auth/passkeys"
COOKIE = auth.ACCESS_COOKIE + "_ceremony"
TTL = 180
MAX_KEYS = 10


class Passkey(Base):
    __tablename__ = "passkeys"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    credential_id = Column(LargeBinary, unique=True, nullable=False)
    public_key = Column(LargeBinary, nullable=False)
    handle = Column(LargeBinary, nullable=False)
    counter = Column(BigInteger, nullable=False)
    label = Column(String(60), nullable=False)
    created = Column(BigInteger, nullable=False)
    last_used = Column(BigInteger)


class Ceremony(Base):
    __tablename__ = "passkey_challenges"
    ticket = Column(String(64), primary_key=True)
    challenge = Column(LargeBinary, nullable=False)
    expires = Column(BigInteger, nullable=False, index=True)
    # Login challenges have neither a session binding nor a registration handle.
    binding = Column(String(64))
    handle = Column(LargeBinary)


class Enrollment(BaseModel):
    credential: dict
    label: str = Field(default="My passkey", max_length=60)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def require_browser(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if request.method != "GET" and request.headers.get("origin") != ORIGIN:
        raise HTTPException(403, "Use the app's own sign-in page.")


def recent_session(request: Request):
    token = request.cookies.get(auth.ACCESS_COOKIE, "")
    try:
        issued = jwt.decode(token, auth.SECRET_KEY, algorithms=["HS256"],
                            options={"require": ["exp", "iat"]})["iat"]
        if int(time.time()) - int(issued) <= 600 and not request.headers.get("authorization"):
            return digest(token)
    except (jwt.PyJWTError, ValueError, TypeError):
        pass
    raise HTTPException(403, "Sign out and sign back in before changing passkeys.")


def issue(db, response, options, binding=None, handle=None):
    now = int(time.time())
    ticket = secrets.token_urlsafe(32)
    db.execute(delete(Ceremony).where(Ceremony.expires <= now))
    db.add(Ceremony(ticket=digest(ticket), challenge=options.challenge, expires=now + TTL,
                    binding=binding, handle=handle))
    db.commit()
    response.set_cookie(COOKIE, ticket, path=PREFIX, max_age=TTL, httponly=True,
                        secure=auth.cookie_secure(), samesite="strict")
    return json.loads(options_to_json(options))


def consume(db, request, response, binding=None):
    # Claim exactly once across serverless instances, even if verification fails.
    ticket = digest(request.cookies.get(COOKIE, ""))
    row = db.execute(delete(Ceremony).where(Ceremony.ticket == ticket).returning(
        Ceremony.challenge, Ceremony.expires, Ceremony.binding, Ceremony.handle
    )).first()
    db.commit()
    response.delete_cookie(COOKIE, path=PREFIX, secure=auth.cookie_secure(), httponly=True)
    if not row or row.expires <= time.time() or row.binding != binding:
        raise HTTPException(400, "This passkey request expired. Please start again.")
    return row


def install(app, get_db, current_user, rate_limit):
    router = APIRouter(prefix=PREFIX, dependencies=[Depends(require_browser)])
    limited = [Depends(rate_limit)]

    @router.get("")
    def list_keys(user: User = Depends(current_user), db: Session = Depends(get_db)):
        return [{"id": k.id, "label": k.label, "created": k.created, "lastUsed": k.last_used}
                for k in db.query(Passkey).filter_by(user_id=user.id).order_by(Passkey.id.desc())]

    @router.post("/register/options", dependencies=limited)
    def start_registration(response: Response, user: User = Depends(current_user),
                           binding: str = Depends(recent_session), db: Session = Depends(get_db)):
        keys = db.query(Passkey).filter_by(user_id=user.id).all()
        if len(keys) >= MAX_KEYS:
            raise HTTPException(409, "Remove an old passkey before adding another.")
        handle = keys[0].handle if keys else secrets.token_bytes(32)
        options = generate_registration_options(
            rp_id=RP_ID, rp_name=RP_NAME, user_id=handle, user_name=user.email,
            user_display_name=user.display_name, timeout=120000,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED, require_resident_key=True,
                user_verification=UserVerificationRequirement.REQUIRED),
            exclude_credentials=[PublicKeyCredentialDescriptor(id=k.credential_id) for k in keys],
        )
        return issue(db, response, options, binding, handle)

    @router.post("/register/verify", dependencies=limited)
    def finish_registration(body: Enrollment, request: Request, response: Response,
                            user: User = Depends(current_user), binding: str = Depends(recent_session),
                            db: Session = Depends(get_db)):
        flow = consume(db, request, response, binding)
        try:
            result = verify_registration_response(
                credential=body.credential, expected_challenge=flow.challenge,
                expected_origin=ORIGIN, expected_rp_id=RP_ID, require_user_verification=True)
        except (WebAuthnException, ValueError, TypeError, KeyError, IndexError) as exc:
            raise HTTPException(400, "Passkey could not be verified. Please try again.") from exc
        if db.query(Passkey).filter_by(user_id=user.id).count() >= MAX_KEYS:
            raise HTTPException(409, "Remove an old passkey before adding another.")
        key = Passkey(user_id=user.id, credential_id=result.credential_id,
                      public_key=result.credential_public_key, handle=flow.handle,
                      counter=result.sign_count, label=body.label.strip() or "My passkey",
                      created=int(time.time()))
        db.add(key)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "This passkey is already registered.") from exc
        return {"ok": True}

    @router.post("/login/options", dependencies=limited)
    def start_login(response: Response, db: Session = Depends(get_db)):
        options = generate_authentication_options(
            rp_id=RP_ID, timeout=120000, user_verification=UserVerificationRequirement.REQUIRED)
        return issue(db, response, options)

    @router.post("/login/verify", dependencies=limited)
    def finish_login(credential: dict, request: Request, response: Response, db: Session = Depends(get_db)):
        flow = consume(db, request, response)
        rejected = HTTPException(401, "Passkey sign-in failed. Try another sign-in method.")
        try:
            parsed = parse_authentication_credential_json(credential)
            key = db.query(Passkey).filter_by(credential_id=parsed.raw_id).with_for_update().first()
            if not key or parsed.response.user_handle != key.handle:
                raise rejected
            result = verify_authentication_response(
                credential=parsed, expected_challenge=flow.challenge, expected_origin=ORIGIN,
                expected_rp_id=RP_ID, credential_public_key=key.public_key,
                credential_current_sign_count=key.counter, require_user_verification=True)
        except (WebAuthnException, ValueError, TypeError, KeyError, IndexError) as exc:
            raise rejected from exc
        user = db.get(User, key.user_id)
        if not user or not getattr(user, "is_active", True):
            raise rejected
        key.counter = result.new_sign_count
        key.last_used = int(time.time())
        user.last_login_at = datetime.now(timezone.utc)
        token = auth.create_access_token(user.email, user.role)
        db.commit()
        auth.set_auth_cookies(response, token)
        return {"ok": True}

    @router.delete("/{key_id}", dependencies=[Depends(recent_session), Depends(rate_limit)])
    def revoke(key_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        removed = db.query(Passkey).filter_by(id=key_id, user_id=user.id).delete()
        if not removed:
            raise HTTPException(404, "Passkey not found.")
        db.commit()
        return {"ok": True}

    app.include_router(router)
