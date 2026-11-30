from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from sqlalchemy import delete
from sqlmodel import select

from app.database import DatabaseSession
from app.models import (
    Appointment, AuditLog, AuthSession, Biometric, BiometricRequest, Department,
    Role, User, Visit, Visitor,
)
from app.operations import begin, commit, find, record, view
from app.schemas import Name, Password
from app.security import Administrator, CurrentIdentity, VisitorOperator, password_hash

router = APIRouter()


class DepartmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: Name
    descricao: Annotated[str, StringConstraints(max_length=500)] | None = None
    andar: int = Field(default=1, ge=0, le=99)


class UserInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: Name
    email: EmailStr
    perfil: Role
    senha: Password


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: Name
    perfil: Role
    ativo: bool


@router.get("/departamentos")
def departments(db: DatabaseSession, identity: CurrentIdentity, ativos: bool = True):
    query = select(Department).order_by(Department.nome)
    if ativos or identity.user.perfil != Role.ADMIN:
        query = query.where(Department.ativo)
    return [view(item) for item in db.exec(query)]


@router.post("/departamentos", status_code=201)
def add_department(data: DepartmentInput, db: DatabaseSession, actor: Administrator):
    item = Department(**data.model_dump())
    db.add(item)
    record(db, actor, "departamentos", item, "criar")
    commit(db)
    return view(item)


@router.put("/departamentos/{item_id}")
def edit_department(item_id: UUID, data: DepartmentInput, db: DatabaseSession, actor: Administrator):
    begin(db)
    item = find(db, Department, item_id)
    item.sqlmodel_update(data.model_dump())
    record(db, actor, "departamentos", item, "editar")
    commit(db)
    return view(item)


@router.post("/departamentos/{item_id}/desativar")
def disable_department(item_id: UUID, db: DatabaseSession, actor: Administrator):
    begin(db)
    item = find(db, Department, item_id)
    if item.ativo:
        item.ativo = False
        record(db, actor, "departamentos", item, "desativar")
        commit(db)
    return view(item)


@router.get("/anfitrioes")
def hosts(db: DatabaseSession, _actor: VisitorOperator):
    query = select(User).where(User.ativo, User.perfil == Role.HOST).order_by(User.nome)
    return [{"id": item.id, "nome": item.nome} for item in db.exec(query)]


@router.get("/usuarios")
def users(db: DatabaseSession, _actor: Administrator):
    return [view(item, ("senha_hash",)) for item in db.exec(select(User).order_by(User.nome))]


@router.post("/usuarios", status_code=201)
def add_user(data: UserInput, db: DatabaseSession, actor: Administrator):
    item = User(nome=data.nome, email=data.email.casefold(), perfil=data.perfil,
                senha_hash=password_hash.hash(data.senha))
    db.add(item)
    record(db, actor, "usuarios", item, "criar")
    commit(db)
    return view(item, ("senha_hash",))


@router.put("/usuarios/{item_id}")
def edit_user(item_id: UUID, data: UserUpdate, db: DatabaseSession, actor: Administrator):
    begin(db)
    item = find(db, User, item_id)
    if item.id == actor.id and (not data.ativo or data.perfil != Role.ADMIN):
        raise HTTPException(409, "Outra conta administradora deve executar essa alteração")
    if not data.ativo or item.perfil != data.perfil:
        db.execute(delete(AuthSession).where(AuthSession.usuario_id == item.id))
    item.sqlmodel_update(data.model_dump())
    record(db, actor, "usuarios", item, "editar" if data.ativo else "desativar")
    commit(db)
    return view(item, ("senha_hash",))


@router.get("/auditoria")
def audit_logs(db: DatabaseSession, _actor: Administrator,
               offset: Annotated[int, Query(ge=0)] = 0,
               limite: Annotated[int, Query(ge=1, le=100)] = 50):
    query = select(AuditLog).order_by(AuditLog.criado_em.desc(), AuditLog.id)
    return [view(item) for item in db.exec(query.offset(offset).limit(limite))]


class ResetData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmacao: Literal["EXCLUIR TODOS OS DADOS"]


@router.post("/administracao/excluir-dados", status_code=204)
def reset_data(_data: ResetData, db: DatabaseSession, actor: Administrator):
    begin(db)
    for model in (Visit, Appointment, Biometric, BiometricRequest, Visitor, Department, AuditLog):
        db.execute(delete(model))
    db.add(AuditLog(usuario_id=actor.id, acao="excluir_dados", entidade="administracao",
                    entidade_id=actor.id))
    commit(db)
