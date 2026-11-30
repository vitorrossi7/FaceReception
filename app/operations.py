from datetime import UTC
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.models import AuditLog


def begin(db):
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def record(db, actor, entity, item, action, previous=None):
    db.add(AuditLog(usuario_id=actor.id if actor else None,
                    origem="conta" if actor else "totem", entidade=entity,
                    entidade_id=item.id, acao=action, dados_anteriores=previous))


def commit(db):
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "A operação conflita com um registro existente") from error


def find(db, model, item_id: UUID | str):
    item = db.get(model, str(item_id))
    if item is None:
        raise HTTPException(404, "Registro não encontrado")
    return item


def utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def view(item, omit=()):
    return {
        field: utc(value).isoformat() if hasattr(value, "tzinfo") else value
        for field, value in item.model_dump().items() if field not in omit
    }
