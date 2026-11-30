import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash

from app.database import DatabaseSession
from app.models import AuthSession, Role, User, utc_now

password_hash = PasswordHash.recommended()
dummy_hash = password_hash.hash(secrets.token_urlsafe(32))
bearer = OAuth2PasswordBearer(tokenUrl="/auth/token")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def unauthorized() -> HTTPException:
    return HTTPException(401, "Credenciais inválidas ou sessão expirada",
                         headers={"WWW-Authenticate": "Bearer"})


@dataclass
class Identity:
    user: User
    session: AuthSession


def authenticate(
    token: Annotated[str, Depends(bearer)], db: DatabaseSession,
) -> Identity:
    if len(token) != 43:
        raise unauthorized()
    session = db.get(AuthSession, digest(token))
    if session is None or session.expira_em.replace(tzinfo=UTC) <= utc_now():
        raise unauthorized()
    user = db.get(User, session.usuario_id)
    if user is None or not user.ativo:
        raise unauthorized()
    return Identity(user, session)


CurrentIdentity = Annotated[Identity, Depends(authenticate)]


def permit(*roles: Role):
    def require(identity: CurrentIdentity) -> User:
        if identity.user.perfil not in roles:
            raise HTTPException(403, "Permissão insuficiente")
        return identity.user

    return require


VisitorOperator = Annotated[User, Depends(permit(Role.ADMIN, Role.RECEPTIONIST))]
Administrator = Annotated[User, Depends(permit(Role.ADMIN))]
