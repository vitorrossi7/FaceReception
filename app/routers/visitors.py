from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import delete, or_
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.database import DatabaseSession
from app.models import AuditLog, Biometric, User, Visitor, utc_now
from app.schemas import VisitorCreate, VisitorRead, VisitorUpdate
from app.security import Administrator, VisitorOperator

router = APIRouter(prefix="/visitantes", tags=["Visitantes"])


def get_visitor(visitor_id: UUID, db: DatabaseSession) -> Visitor:
    visitor = db.get(Visitor, str(visitor_id))
    if visitor is None:
        raise HTTPException(404, "Visitante não encontrado")
    return visitor


def audit(db: DatabaseSession, actor: User, visitor: Visitor, action: str) -> None:
    db.add(AuditLog(usuario_id=actor.id, acao=action, entidade="visitantes", entidade_id=visitor.id))


@router.post("", response_model=VisitorRead, status_code=201)
def create_visitor(data: VisitorCreate, db: DatabaseSession, actor: VisitorOperator):
    visitor = Visitor(**data.model_dump())
    db.add(visitor)
    audit(db, actor, visitor, "criar")
    db.commit()
    db.refresh(visitor)
    return visitor


@router.get("", response_model=list[VisitorRead])
def list_visitors(
    db: DatabaseSession,
    _actor: VisitorOperator,
    ativo: bool = True,
    busca: Annotated[str | None, Query(min_length=1, max_length=120)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=100)] = 20,
):
    query = select(Visitor).where(Visitor.ativo == ativo)
    if busca is not None:
        query = query.where(or_(Visitor.nome.icontains(busca, autoescape=True),
                                Visitor.email.icontains(busca, autoescape=True)))
    return db.exec(query.order_by(Visitor.criado_em.desc(), Visitor.id)
                   .offset(offset).limit(limite)).all()


@router.get("/{visitor_id}", response_model=VisitorRead)
def read_visitor(visitor_id: UUID, db: DatabaseSession, _actor: VisitorOperator):
    return get_visitor(visitor_id, db)


@router.patch("/{visitor_id}", response_model=VisitorRead)
def update_visitor(
    visitor_id: UUID, data: VisitorUpdate, db: DatabaseSession, actor: VisitorOperator,
):
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    visitor = get_visitor(visitor_id, db)
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "Informe pelo menos um campo para editar")
    visitor.sqlmodel_update(changes)
    audit(db, actor, visitor, "editar")
    db.commit()
    db.refresh(visitor)
    return visitor


@router.post("/{visitor_id}/desativar", response_model=VisitorRead)
def deactivate_visitor(visitor_id: UUID, db: DatabaseSession, actor: VisitorOperator):
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    visitor = get_visitor(visitor_id, db)
    if visitor.ativo:
        visitor.ativo = False
        visitor.desativado_em = utc_now()
        db.execute(delete(Biometric).where(Biometric.visitante_id == visitor.id))
        audit(db, actor, visitor, "desativar")
    db.commit()
    return visitor


@router.delete("/{visitor_id}", status_code=204)
def delete_visitor(visitor_id: UUID, db: DatabaseSession, actor: Administrator) -> None:
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    visitor = get_visitor(visitor_id, db)
    if visitor.ativo:
        raise HTTPException(409, "Desative o cadastro antes da exclusão definitiva")
    db.delete(visitor)
    audit(db, actor, visitor, "excluir")
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if getattr(error.orig, "sqlite_errorname", "") in {
            "SQLITE_CONSTRAINT_FOREIGNKEY", "SQLITE_CONSTRAINT_TRIGGER",
        }:
            raise HTTPException(409, "Cadastro vinculado a agendamentos ou visitas") from error
        raise
