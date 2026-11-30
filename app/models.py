from datetime import UTC, datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import CheckConstraint, Index, text
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid4())


class Role(StrEnum):
    ADMIN = "admin"
    RECEPTIONIST = "recepcionista"
    HOST = "anfitriao"


class User(SQLModel, table=True):
    __tablename__ = "usuarios"

    id: str = Field(default_factory=new_id, primary_key=True)
    nome: str
    email: str = Field(unique=True)
    senha_hash: str
    perfil: Role
    ativo: bool = True


class Visitor(SQLModel, table=True):
    __tablename__ = "visitantes"

    id: str = Field(default_factory=new_id, primary_key=True)
    nome: str
    email: str | None = None
    telefone: str | None = None
    ativo: bool = Field(default=True, index=True)
    criado_em: datetime = Field(default_factory=utc_now)
    desativado_em: datetime | None = None


class Biometric(SQLModel, table=True):
    __tablename__ = "biometrias"
    __table_args__ = (CheckConstraint("modelo = 'face-api.js' AND versao = '0.22.2'",
                                      name="modelo_biometrico"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    visitante_id: str = Field(foreign_key="visitantes.id", ondelete="CASCADE", unique=True)
    embedding_criptografado: bytes
    modelo: str
    versao: str
    autorizado_em: datetime
    expira_em: datetime = Field(index=True)
    autorizado_por: str = Field(foreign_key="usuarios.id")


class BiometricRequest(SQLModel, table=True):
    __tablename__ = "solicitacoes_biometricas"

    id: str = Field(default_factory=new_id, primary_key=True)
    email: str = Field(unique=True)
    embedding_criptografado: bytes
    autorizado_em: datetime
    expira_em: datetime = Field(index=True)


class Department(SQLModel, table=True):
    __tablename__ = "departamentos"

    id: str = Field(default_factory=new_id, primary_key=True)
    nome: str = Field(unique=True)
    descricao: str | None = None
    andar: int = 1
    ativo: bool = True


class Appointment(SQLModel, table=True):
    __tablename__ = "agendamentos"
    __table_args__ = (CheckConstraint("fim > inicio", name="horario_agendamento"),)

    id: str = Field(default_factory=new_id, primary_key=True)
    visitante_id: str = Field(foreign_key="visitantes.id", ondelete="RESTRICT", index=True)
    anfitriao_id: str = Field(foreign_key="usuarios.id")
    departamento_id: str = Field(foreign_key="departamentos.id")
    inicio: datetime
    fim: datetime
    status: str = "agendado"
    codigo: str = Field(default_factory=new_id, unique=True)
    finalidade: str


class Visit(SQLModel, table=True):
    __tablename__ = "visitas"
    __table_args__ = (
        CheckConstraint(
            "saida_em IS NULL OR (entrada_em IS NOT NULL AND saida_em >= entrada_em)",
            name="horario_visita",
        ),
        Index("uma_visita_presente_por_visitante", "visitante_id", unique=True,
              sqlite_where=text("status = 'presente'")),
    )

    id: str = Field(default_factory=new_id, primary_key=True)
    agendamento_id: str | None = Field(default=None, foreign_key="agendamentos.id", unique=True)
    visitante_id: str = Field(foreign_key="visitantes.id", ondelete="RESTRICT", index=True)
    departamento_id: str | None = Field(default=None, foreign_key="departamentos.id")
    anfitriao_id: str | None = Field(default=None, foreign_key="usuarios.id")
    finalidade: str | None = None
    entrada_em: datetime | None = None
    saida_em: datetime | None = None
    status: str = "aguardando"
    metodo_identificacao: str = "manual"


class AuditLog(SQLModel, table=True):
    __tablename__ = "logs_auditoria"

    id: str = Field(default_factory=new_id, primary_key=True)
    usuario_id: str | None = Field(default=None, foreign_key="usuarios.id")
    origem: str = "conta"
    dados_anteriores: str | None = None
    acao: str
    entidade: str
    entidade_id: str = Field(index=True)
    criado_em: datetime = Field(default_factory=utc_now)


class AuthSession(SQLModel, table=True):
    __tablename__ = "sessoes"

    token_hash: str = Field(primary_key=True)
    usuario_id: str = Field(foreign_key="usuarios.id", ondelete="CASCADE")
    expira_em: datetime = Field(index=True)
