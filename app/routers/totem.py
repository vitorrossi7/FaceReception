from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlmodel import select

from app.database import DatabaseSession
from app.models import Appointment, Department, Visit, Visitor, utc_now
from app.operations import begin, utc
from app.routers.reception import active, scheduled, scheduled_arrival

router = APIRouter(prefix="/totem", tags=["Totem"])


class Identification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    codigo: UUID | None = None
    metodo: Literal["manual", "facial_simulado"] = "manual"
    resultado: Literal["reconhecido", "sem_rosto", "multiplos", "camera", "inconclusivo"] = "reconhecido"


def identify(request, db, data):
    if data.metodo == "facial_simulado":
        if not request.app.state.settings.simular_facial:
            raise HTTPException(403, "Identificação facial desabilitada. Use o código ou procure a recepção.")
        messages = {
            "sem_rosto": "Nenhum rosto detectado",
            "multiplos": "Mais de um rosto detectado",
            "camera": "Câmera indisponível",
            "inconclusivo": "Identificação inconclusiva",
        }
        if data.resultado in messages:
            raise HTTPException(422, messages[data.resultado] + ". Use o código ou procure a recepção.")
    item = db.exec(select(Appointment).where(Appointment.codigo == str(data.codigo))).first()
    if item is None:
        raise HTTPException(404, "Agendamento não localizado. Procure a recepção.")
    return item, validate_arrival(db, item)


def validate_arrival(db, item):
    scheduled(item)
    visitor = active(db, Visitor, item.visitante_id)
    if not utc(item.inicio) <= utc_now() <= utc(item.fim):
        raise HTTPException(409, "Agendamento fora do horário. Procure a recepção.")
    if db.exec(select(Visit.id).where(Visit.visitante_id == visitor.id, Visit.status == "presente")).first():
        raise HTTPException(409, "A entrada desse visitante já foi registrada.")
    return visitor


@router.get("/config")
def config(request: Request):
    return {"simular_facial": request.app.state.settings.simular_facial}


def destination(db, item):
    department = db.get(Department, item.departamento_id)
    return {"departamento": department.nome, "andar": department.andar}


@router.post("/identificar")
def preview(data: Identification, request: Request, db: DatabaseSession):
    item, visitor = identify(request, db, data)
    return {"nome": visitor.nome, "inicio": utc(item.inicio).isoformat(), **destination(db, item)}


class Confirmation(Identification):
    confirmar: Literal[True]


@router.post("/confirmar", status_code=201)
def confirm(data: Confirmation, request: Request, db: DatabaseSession):
    begin(db)
    item, _ = identify(request, db, data)
    scheduled_arrival(db, item, None, data.metodo)
    return {"mensagem": "Entrada registrada", **destination(db, item)}
