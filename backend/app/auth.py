import hashlib
import hmac
import os
import secrets
import math
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_session, scope
from app.protection import fingerprint
from app.models import AuthSession, Category, User, LoginLimit, new_id

router = APIRouter(prefix="/v1/auth")
Db = Annotated[Session, Depends(get_session)]
COOKIE = "mycoins_session"
SESSION_SECONDS = 12 * 3600
IDLE = timedelta(minutes=30)


def password_hash(password: str, salt: bytes | None = None, legacy=False) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8,
                            p=1 if legacy else 3, maxmem=64 * 1024 * 1024)
    return ("" if legacy else "s2:") + salt.hex() + ":" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.removeprefix("s2:").split(":")
        expected = password_hash(password, bytes.fromhex(salt), not stored.startswith("s2:"))
        return hmac.compare_digest(expected, stored)
    except (ValueError, TypeError):
        return False


_dummy_hash = password_hash(secrets.token_urlsafe(32))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def utc(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def check_limits(db, request, email, action):
    # Only the TLS proxy can supply this header on the private API network.
    ip = request.headers.get("x-real-ip") if os.getenv("TRUST_PROXY") == "1" else None
    ip = ip or (request.client.host if request.client else "local")
    keys = [fingerprint(action + ":account:" + email), fingerprint(action + ":ip:" + ip)]
    scope(db, account=keys[0], ip=keys[1])
    if db.get_bind().dialect.name == "postgresql":
        for k in sorted(keys):
            db.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": int(k[:15], 16)})
    now = datetime.now(timezone.utc)
    limits = []
    for k, threshold in zip(keys, (5, 20)):
        item = db.get(LoginLimit, k)
        if item and item.blocked_until and utc(item.blocked_until) > now:
            delay = math.ceil((utc(item.blocked_until) - now).total_seconds())
            raise HTTPException(429, "Muitas tentativas. Aguarde e tente novamente.",
                                headers={"Retry-After": str(delay)})
        limits.append((item or LoginLimit(bucket=k, failures=0), threshold))
    return limits


def failed(db, limits):
    now = datetime.now(timezone.utc)
    for item, threshold in limits:
        if item.last_failure and now - utc(item.last_failure) >= timedelta(minutes=15):
            item.failures = 0
        item.failures += 1
        item.last_failure = now
        if item.failures >= threshold:
            item.blocked_until = now + timedelta(seconds=min(900, 30 * 2 ** min(5, item.failures - threshold)))
        db.add(item)
    db.commit()


class Credentials(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=12, max_length=128)
    setup_token: str = Field(default="", max_length=128)


def start_session(db: Session, user: User, response: Response):
    token = secrets.token_urlsafe(32)
    scope(db, token=token_hash(token), uid=user.id)
    db.add(AuthSession(token_hash=token_hash(token), user_id=user.id,
                       expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=True,
                        samesite="strict", path="/")


def current_user(request: Request, db: Db) -> User:
    token = request.cookies.get(COOKIE, "")
    if not token:
        raise HTTPException(401, "Entre na sua conta")
    scope(db, token=token_hash(token))
    session = db.get(AuthSession, token_hash(token))
    expires = session.expires_at if session else None
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if not session or expires <= now or now - utc(session.last_seen) >= IDLE:
        raise HTTPException(401, "Sessão expirada")
    scope(db, uid=session.user_id)
    if now - utc(session.last_seen) >= timedelta(minutes=1):
        session.last_seen = now
        db.commit()
    user = db.get(User, session.user_id)
    if not user:
        raise HTTPException(401, "Sessão inválida")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


@router.post("/register", status_code=201)
def register(data: Credentials, request: Request, response: Response, db: Db):
    email = data.email.strip().casefold()
    limits = check_limits(db, request, email, "register")
    expected = os.getenv("MYCOINS_SETUP_TOKEN", "")
    if not expected or not hmac.compare_digest(data.setup_token.encode(), expected.encode()):
        failed(db, limits)
        raise HTTPException(403, "Código de configuração inválido.")
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(7900241)"))
    user = User(id=new_id(), email=email, email_index=fingerprint(email), password_hash=password_hash(data.password))
    scope(db, uid=user.id)
    db.add(user)
    try:
        db.flush()
        if not db.scalar(select(Category.id).where(Category.user_id == user.id).limit(1)):
            from app.services import seed_categories
            seed_categories(db, user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "E-mail já cadastrado") from None
    start_session(db, user, response)
    return {"id": user.id, "email": user.email, "timezone": user.timezone}


@router.post("/login")
def login(data: Credentials, request: Request, response: Response, db: Db):
    email = data.email.strip().casefold()
    limits = check_limits(db, request, email, "login")
    lookup = fingerprint(email)
    scope(db, login=lookup)
    user = db.scalar(select(User).where(User.email_index == lookup))
    if not verify_password(data.password, user.password_hash if user else _dummy_hash) or not user:
        failed(db, limits)
        raise HTTPException(401, "E-mail ou senha inválidos")
    scope(db, uid=user.id, login="")
    if not user.password_hash.startswith("s2:"):
        user.password_hash = password_hash(data.password)
    if limits[0][0].last_failure:
        db.delete(limits[0][0])
    start_session(db, user, response)
    return {"id": user.id, "email": user.email, "timezone": user.timezone}


@router.get("/me")
def me(user: CurrentUser):
    return {"id": user.id, "email": user.email, "timezone": user.timezone}


class Preferences(BaseModel):
    timezone: str = Field(max_length=60)


@router.put("/preferences")
def preferences(data: Preferences, db: Db, user: CurrentUser):
    from app.ownership import audit
    try:
        ZoneInfo(data.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Fuso horário inválido") from None
    user.timezone = data.timezone
    audit(db, user.id, "update", "preferences", user.id)
    db.commit()
    return {"id": user.id, "email": user.email, "timezone": user.timezone}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Db):
    token = request.cookies.get(COOKIE)
    if token:
        scope(db, token=token_hash(token))
        db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash(token)))
        db.commit()
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
