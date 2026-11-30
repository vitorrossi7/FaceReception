import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestFormStrict
from sqlalchemy import delete
from sqlmodel import select

from app.database import DatabaseSession
from app.models import AuthSession, User, utc_now
from app.schemas import Token, UserRead
from app.security import CurrentIdentity, digest, dummy_hash, password_hash, unauthorized

router = APIRouter(prefix="/auth", tags=["Autenticação"])


@router.post("/token")
def login(
    request: Request,
    form: Annotated[OAuth2PasswordRequestFormStrict, Depends()],
    db: DatabaseSession,
) -> Token:
    if len(form.username) > 254 or not form.password:
        raise unauthorized()

    login_name = form.username.strip().casefold()
    email = "admin@facereception.example.com" if login_name == "admin" else login_name
    user = db.exec(select(User).where(User.email == email)).first()
    if not password_hash.verify(form.password, user.senha_hash if user else dummy_hash):
        raise unauthorized()
    if user is None or not user.ativo:
        raise unauthorized()

    token = secrets.token_urlsafe(32)
    lifetime = timedelta(minutes=request.app.state.settings.session_minutes)
    now = utc_now()
    db.execute(delete(AuthSession).where(AuthSession.expira_em <= now))
    db.add(AuthSession(token_hash=digest(token), usuario_id=user.id, expira_em=now + lifetime))
    db.commit()
    return Token(access_token=token, expires_in=int(lifetime.total_seconds()))


@router.get("/me", response_model=UserRead)
def me(identity: CurrentIdentity):
    return identity.user


@router.post("/logout", status_code=204)
def logout(identity: CurrentIdentity, db: DatabaseSession) -> None:
    db.delete(identity.session)
    db.commit()
