from datetime import UTC, datetime
from typing import Annotated

from pydantic import (
    AfterValidator, BaseModel, ConfigDict, EmailStr, StringConstraints, field_serializer,
)

from app.models import Role

Password = Annotated[str, StringConstraints(min_length=1)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Phone = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=7, max_length=25,
                           pattern=r"^\+?[0-9][0-9(). -]*[0-9]$")
]


def validate_phone(value: str) -> str:
    if not 7 <= sum(char.isdigit() for char in value) <= 15:
        raise ValueError("O telefone deve ter de 7 a 15 dígitos")
    return value


ContactPhone = Annotated[Phone, AfterValidator(validate_phone)]


class VisitorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nome: Name
    email: EmailStr | None = None
    telefone: ContactPhone | None = None


class VisitorUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nome: Name = None  # omitted in PATCH; explicit null fails field validation
    email: EmailStr | None = None
    telefone: ContactPhone | None = None


class VisitorRead(BaseModel):
    id: str
    nome: str
    email: str | None
    telefone: str | None
    ativo: bool
    criado_em: datetime
    desativado_em: datetime | None

    @field_serializer("criado_em", "desativado_em")
    def serialize_utc(self, value: datetime | None) -> str | None:
        return (value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)).isoformat() if value is not None else None


class UserRead(BaseModel):
    id: str
    nome: str
    email: EmailStr
    perfil: Role


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
