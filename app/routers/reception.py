import csv
import io
import json
from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlmodel import select

from app.database import DatabaseSession
from app.models import Appointment, Department, Role, User, Visit, Visitor, new_id, utc_now
from app.operations import begin, commit, find, record, utc, view
from app.schemas import Name
from app.security import CurrentIdentity, VisitorOperator

router = APIRouter()


class AppointmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visitante_id: UUID
    departamento_id: UUID
    anfitriao_id: UUID
    inicio: AwareDatetime
    fim: AwareDatetime
    finalidade: Name


class WalkInInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visitante_id: UUID
    departamento_id: UUID
    anfitriao_id: UUID
    finalidade: Name


def active(db, model, item_id):
    item = find(db, model, item_id)
    if not item.ativo or (model == User and item.perfil != Role.HOST):
        raise HTTPException(409, "Visitante, departamento ou anfitrião indisponível")
    return item


def labels(db, item):
    result = view(item)
    for attribute, model in (("visitante", Visitor), ("departamento", Department), ("anfitriao", User)):
        item_id = result.get(attribute + "_id")
        if item_id:
            result[attribute] = db.get(model, item_id).nome
    return result


def day_range(request, day):
    zone = ZoneInfo(request.app.state.settings.timezone)
    return [utc(datetime.combine(value, time.min, zone)) for value in (day, day + timedelta(days=1))]


def visible(query, model, user):
    if user.perfil == Role.HOST:
        query = query.where(model.anfitriao_id == user.id)
    return query


def own(item, user):
    if user.perfil == Role.HOST and item.anfitriao_id != user.id:
        raise HTTPException(404, "Registro não encontrado")


def appointment_values(db, data):
    if data.fim <= data.inicio:
        raise HTTPException(422, "O fim deve ser posterior ao início")
    active(db, Visitor, data.visitante_id)
    active(db, Department, data.departamento_id)
    active(db, User, data.anfitriao_id)
    return {**data.model_dump(mode="json"), "inicio": utc(data.inicio), "fim": utc(data.fim)}


@router.get("/agendamentos")
def appointments(request: Request, db: DatabaseSession, identity: CurrentIdentity,
                 dia: date | None = None, status: str | None = None,
                 departamento_id: UUID | None = None, anfitriao_id: UUID | None = None):
    query = visible(select(Appointment), Appointment, identity.user)
    if dia:
        start, end = day_range(request, dia)
        query = query.where(Appointment.inicio >= start, Appointment.inicio < end)
    for field, value in ((Appointment.status, status), (Appointment.departamento_id, departamento_id),
                         (Appointment.anfitriao_id, anfitriao_id)):
        if value is not None:
            query = query.where(field == str(value))
    return [labels(db, item) for item in db.exec(query.order_by(Appointment.inicio))]


@router.get("/agendamentos/{item_id}")
def read_appointment(item_id: UUID, db: DatabaseSession, identity: CurrentIdentity):
    item = find(db, Appointment, item_id)
    own(item, identity.user)
    return labels(db, item)


@router.post("/agendamentos", status_code=201)
def create_appointment(data: AppointmentInput, db: DatabaseSession, actor: VisitorOperator):
    begin(db)
    item = Appointment(**appointment_values(db, data))
    db.add(item)
    record(db, actor, "agendamentos", item, "criar")
    commit(db)
    return labels(db, item)


def scheduled(item):
    if item.status != "agendado":
        raise HTTPException(409, "Agendamento cancelado ou entrada já registrada")


@router.put("/agendamentos/{item_id}")
def reschedule(item_id: UUID, data: AppointmentInput, db: DatabaseSession, actor: VisitorOperator):
    begin(db)
    item = find(db, Appointment, item_id)
    scheduled(item)
    previous = json.dumps(view(item, ("codigo",)), ensure_ascii=False)
    item.sqlmodel_update(appointment_values(db, data))
    item.codigo = new_id()
    record(db, actor, "agendamentos", item, "reagendar", previous)
    commit(db)
    return labels(db, item)


@router.post("/agendamentos/{item_id}/cancelar")
def cancel(item_id: UUID, db: DatabaseSession, actor: VisitorOperator):
    begin(db)
    item = find(db, Appointment, item_id)
    scheduled(item)
    item.status = "cancelado"
    record(db, actor, "agendamentos", item, "cancelar")
    commit(db)
    return labels(db, item)


def arrival(db, values, actor, appointment=None, method="manual"):
    active(db, Visitor, values["visitante_id"])
    if db.exec(select(Visit.id).where(Visit.visitante_id == values["visitante_id"],
                                       Visit.status == "presente")).first():
        raise HTTPException(409, "O visitante já está no local")
    item = Visit(**values, agendamento_id=appointment.id if appointment else None,
                 status="presente", entrada_em=utc_now(), metodo_identificacao=method)
    if appointment:
        appointment.status = "entrada_registrada"
    db.add(item)
    record(db, actor, "visitas", item, "entrada")
    commit(db)
    return item


def scheduled_arrival(db, item, actor, method="manual"):
    scheduled(item)
    return arrival(db, {key: getattr(item, key) for key in
                        ("visitante_id", "departamento_id", "anfitriao_id", "finalidade")},
                   actor, item, method)


@router.post("/agendamentos/{item_id}/entrada", status_code=201)
def check_in(item_id: UUID, db: DatabaseSession, actor: VisitorOperator):
    begin(db)
    return labels(db, scheduled_arrival(db, find(db, Appointment, item_id), actor))


@router.post("/visitas/avulsa", status_code=201)
def walk_in(data: WalkInInput, db: DatabaseSession, actor: VisitorOperator):
    begin(db)
    active(db, Department, data.departamento_id)
    active(db, User, data.anfitriao_id)
    return labels(db, arrival(db, data.model_dump(mode="json"), actor))


@router.post("/visitas/{item_id}/saida")
def check_out(item_id: UUID, db: DatabaseSession, actor: VisitorOperator):
    begin(db)
    item = find(db, Visit, item_id)
    if item.status != "presente":
        raise HTTPException(409, "A visita não está em andamento")
    item.saida_em = max(utc_now(), utc(item.entrada_em))
    item.status = "concluida"
    record(db, actor, "visitas", item, "saida")
    commit(db)
    return labels(db, item)


def visit_query(request, user, status=None, visitante_id=None, departamento_id=None, de=None, ate=None):
    query = visible(select(Visit), Visit, user)
    for field, value in ((Visit.status, status), (Visit.visitante_id, visitante_id),
                         (Visit.departamento_id, departamento_id)):
        if value is not None:
            query = query.where(field == str(value))
    if de and ate and de > ate:
        raise HTTPException(422, "Período inválido")
    if de:
        query = query.where(Visit.entrada_em >= day_range(request, de)[0])
    if ate:
        query = query.where(Visit.entrada_em < day_range(request, ate)[1])
    return query.order_by(Visit.entrada_em.desc())


@router.get("/visitas")
def visits(request: Request, db: DatabaseSession, identity: CurrentIdentity,
           status: Literal["presente", "concluida"] | None = None,
           visitante_id: UUID | None = None, departamento_id: UUID | None = None,
           de: date | None = None, ate: date | None = None):
    return [labels(db, item) for item in db.exec(visit_query(
        request, identity.user, status, visitante_id, departamento_id, de, ate))]


@router.get("/visitas/{item_id}")
def read_visit(item_id: UUID, db: DatabaseSession, identity: CurrentIdentity):
    item = find(db, Visit, item_id)
    own(item, identity.user)
    return labels(db, item)


@router.get("/painel")
def dashboard(request: Request, db: DatabaseSession, identity: CurrentIdentity):
    day = utc_now().astimezone(ZoneInfo(request.app.state.settings.timezone)).date()
    return {
        "agendamentos": appointments(request, db, identity, dia=day, status="agendado"),
        "presentes": visits(request, db, identity, status="presente"),
        "concluidas": [labels(db, item) for item in db.exec(visible(
            select(Visit).where(Visit.status == "concluida",
                                Visit.saida_em >= day_range(request, day)[0],
                                Visit.saida_em < day_range(request, day)[1]), Visit, identity.user))],
    }


@router.get("/relatorios/visitas.csv")
def export_csv(request: Request, db: DatabaseSession, actor: VisitorOperator,
               status: Literal["presente", "concluida"] | None = None,
               visitante_id: UUID | None = None, departamento_id: UUID | None = None,
               de: date | None = None, ate: date | None = None):
    fields = ("id", "visitante", "departamento", "anfitriao", "entrada_em", "saida_em",
              "status", "metodo_identificacao")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fields, extrasaction="ignore")
    writer.writeheader()
    for item in db.exec(visit_query(request, actor, status, visitante_id, departamento_id, de, ate)):
        row = labels(db, item)
        for key in ("visitante", "departamento", "anfitriao"):
            value = row.get(key, "")
            if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
                row[key] = "'" + value
        writer.writerow(row)
    return Response("\ufeff" + output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="visitas.csv"'})
