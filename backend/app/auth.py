import hashlib
import hmac
import os
import secrets
import threading
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import AuthSession, Card, Category, Expense, Income, Payment, User

router = APIRouter(prefix="/v1/auth")
Db = Annotated[Session, Depends(get_session)]
COOKIE = "mycoins_session"
SESSION_SECONDS = 7 * 24 * 3600
_attempts: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)
    return salt.hex() + ":" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, _ = stored.split(":")
        return hmac.compare_digest(password_hash(password, bytes.fromhex(salt)), stored)
    except (ValueError, TypeError):
        return False


_dummy_hash = password_hash(secrets.token_urlsafe(32))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def rate_limit(request: Request):
    key = request.client.host if request.client else "local"
    now = time.monotonic()
    with _lock:
        if len(_attempts) > 1024:
            for old_key in list(_attempts):
                if not _attempts[old_key] or _attempts[old_key][-1] < now - 60:
                    del _attempts[old_key]
        attempts = _attempts[key]
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 20:
            raise HTTPException(429, "Muitas tentativas. Aguarde um minuto.")
        attempts.append(now)


class Credentials(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=12, max_length=128)
    setup_token: str = Field(default="", max_length=128)


def start_session(db: Session, user: User, response: Response):
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=token_hash(token), user_id=user.id,
                       expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
                        samesite="strict", path="/")


def current_user(request: Request, db: Db) -> User:
    token = request.cookies.get(COOKIE, "")
    if not token:
        raise HTTPException(401, "Entre na sua conta")
    session = db.get(AuthSession, token_hash(token))
    expires = session.expires_at if session else None
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if not session or expires <= datetime.now(timezone.utc):
        raise HTTPException(401, "Sessão expirada")
    user = db.get(User, session.user_id)
    if not user:
        raise HTTPException(401, "Sessão inválida")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


@router.post("/register", status_code=201)
def register(data: Credentials, request: Request, response: Response, db: Db):
    rate_limit(request)
    if db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(7900241)"))
    first = not db.scalar(select(func.count()).select_from(User))
    if first:
        expected = os.getenv("MYCOINS_SETUP_TOKEN", "")
        if not expected or not hmac.compare_digest(data.setup_token.encode(), expected.encode()):
            raise HTTPException(403, "Informe o código de configuração local para a primeira conta.")
    email = data.email.strip().casefold()
    user = User(email=email, password_hash=password_hash(data.password))
    db.add(user)
    try:
        db.flush()
        if first:
            # Os registros da versão anterior pertencem à primeira conta configurada.
            for model in (Category, Card, Expense, Income, Payment):
                db.execute(update(model).where(model.user_id.is_(None)).values(user_id=user.id))
            if not db.scalar(select(Category.id).where(Category.user_id == user.id).limit(1)):
                from app.services import seed_categories
                seed_categories(db, user.id)
        else:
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
    rate_limit(request)
    user = db.scalar(select(User).where(User.email == data.email.strip().casefold()))
    if not verify_password(data.password, user.password_hash if user else _dummy_hash) or not user:
        raise HTTPException(401, "E-mail ou senha inválidos")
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
        db.execute(delete(AuthSession).where(AuthSession.token_hash == token_hash(token)))
        db.commit()
    response.delete_cookie(COOKIE, path="/", samesite="strict")
