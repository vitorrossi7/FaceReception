import json
from datetime import timedelta
from itertools import combinations
from math import dist
from typing import Annotated, Literal
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, FiniteFloat
from sqlalchemy import delete
from sqlmodel import select

from app.database import DatabaseSession
from app.models import Appointment, Biometric, BiometricRequest, Visitor, utc_now
from app.operations import begin, commit, find, record, utc
from app.routers.reception import active, scheduled_arrival
from app.routers.totem import destination, validate_arrival
from app.security import VisitorOperator

router = APIRouter(tags=["Biometria"])
Descriptor = Annotated[list[FiniteFloat], Field(min_length=128, max_length=128)]
COOKIE = "facereception_chegada"


class Samples(BaseModel):
    model_config = ConfigDict(extra="forbid")
    autorizado: Literal[True]
    amostras: Annotated[list[Descriptor], Field(min_length=1, max_length=3)]


class SelfEnrollment(Samples):
    email: EmailStr


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid")
    descritor: Descriptor


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmar: Literal[True]


def cipher(settings):
    key = settings.chave_biometrica
    try:
        return Fernet(key.get_secret_value().encode() if key else b"")
    except ValueError as error:
        raise RuntimeError("Configure FACERECEPTION_CHAVE_BIOMETRICA com uma chave Fernet válida.") from error


def enabled(request):
    if not request.app.state.settings.facial_habilitado:
        raise HTTPException(403, "Identificação facial desabilitada. Use o código ou procure a recepção.")
    return request.app.state.biometric_cipher


def purge(db):
    db.execute(delete(Biometric).where(Biometric.expira_em <= utc_now()))
    db.execute(delete(BiometricRequest).where(BiometricRequest.expira_em <= utc_now()))


@router.get("/visitantes/{item_id}/biometria")
def read_status(item_id: UUID, db: DatabaseSession, _actor: VisitorOperator):
    find(db, Visitor, item_id)
    item = db.exec(select(Biometric).where(Biometric.visitante_id == str(item_id),
                                          Biometric.expira_em > utc_now())).first()
    return {"cadastrada": item is not None, "expira_em": utc(item.expira_em).isoformat() if item else None}


def validate_samples(samples):
    if len(samples) not in (1, 3):
        raise HTTPException(422, "Envie uma foto ou três capturas.")
    for first, second in combinations(samples, 2):
        if not .04 <= dist(first, second) <= .6:
            raise HTTPException(422, "Use três capturas distintas do rosto da mesma pessoa.")


def store(db, request, actor, visitor, encrypted, authorized):
    db.add(Biometric(visitante_id=visitor.id, modelo="face-api.js", versao="0.22.2",
                     embedding_criptografado=encrypted, autorizado_em=authorized,
                     autorizado_por=actor.id, expira_em=utc_now() + timedelta(
                         days=request.app.state.settings.retencao_biometrica_dias)))
    record(db, actor, "visitantes", visitor, "cadastrar_biometria")


@router.put("/visitantes/{item_id}/biometria", status_code=204)
def enroll(item_id: UUID, data: Samples, request: Request, db: DatabaseSession, actor: VisitorOperator):
    box = enabled(request)
    validate_samples(data.amostras)
    begin(db)
    visitor = active(db, Visitor, item_id)
    purge(db)
    db.execute(delete(Biometric).where(Biometric.visitante_id == visitor.id))
    store(db, request, actor, visitor, box.encrypt(json.dumps(data.amostras).encode()), utc_now())
    commit(db)


@router.post("/totem/facial/cadastro", status_code=202)
def request_enrollment(data: SelfEnrollment, request: Request, db: DatabaseSession):
    box = enabled(request)
    if len(data.amostras) != 3:
        raise HTTPException(422, "Capture três amostras do seu rosto.")
    validate_samples(data.amostras)
    begin(db)
    purge(db)
    email = data.email.casefold()
    if not db.exec(select(BiometricRequest).where(BiometricRequest.email == email)).first():
        now = utc_now()
        db.add(BiometricRequest(email=email, embedding_criptografado=box.encrypt(
            json.dumps(data.amostras).encode()), autorizado_em=now, expira_em=now + timedelta(days=1)))
    commit(db)
    return {"mensagem": "Solicitação recebida. Procure a recepção para confirmar seu cadastro."}


@router.get("/biometria/solicitacoes")
def list_requests(db: DatabaseSession, _actor: VisitorOperator):
    rows = db.exec(select(BiometricRequest).where(BiometricRequest.expira_em > utc_now())
                   .order_by(BiometricRequest.autorizado_em))
    return [{"id": row.id, "email": row.email} for row in rows]


@router.post("/biometria/solicitacoes/{item_id}/aprovar", status_code=204)
def approve(item_id: UUID, request: Request, db: DatabaseSession, actor: VisitorOperator):
    enabled(request)
    begin(db)
    enrollment = find(db, BiometricRequest, item_id)
    if utc(enrollment.expira_em) <= utc_now():
        raise HTTPException(409, "Solicitação expirada.")
    matches = [visitor for visitor in db.exec(select(Visitor).where(Visitor.ativo, Visitor.email.is_not(None)))
               if visitor.email.casefold() == enrollment.email]
    if len(matches) != 1:
        raise HTTPException(409, "Cadastre ou corrija o e-mail de um único visitante ativo antes de aprovar.")
    visitor = matches[0]
    purge(db)
    if db.exec(select(Biometric.id).where(Biometric.visitante_id == visitor.id)).first():
        raise HTTPException(409, "O visitante já tem biometria ativa. Use a edição do cadastro para substituí-la.")
    store(db, request, actor, visitor, enrollment.embedding_criptografado, utc(enrollment.autorizado_em))
    db.delete(enrollment)
    commit(db)


@router.delete("/biometria/solicitacoes/{item_id}", status_code=204)
def reject(item_id: UUID, db: DatabaseSession, actor: VisitorOperator):
    begin(db)
    item = find(db, BiometricRequest, item_id)
    db.delete(item)
    record(db, actor, "solicitacoes_biometricas", item, "descartar_solicitacao")
    commit(db)


@router.delete("/visitantes/{item_id}/biometria", status_code=204)
def revoke(item_id: UUID, db: DatabaseSession, actor: VisitorOperator):
    begin(db)
    visitor = find(db, Visitor, item_id)
    deleted = db.execute(delete(Biometric).where(Biometric.visitante_id == visitor.id))
    if deleted.rowcount:
        record(db, actor, "visitantes", visitor, "revogar_biometria")
    commit(db)


def appointment_for_face(db, visitor_id):
    now = utc_now()
    appointments = db.exec(select(Appointment).where(Appointment.visitante_id == visitor_id,
        Appointment.status == "agendado", Appointment.inicio <= now, Appointment.fim >= now)).all()
    if len(appointments) != 1:
        raise HTTPException(409, "A recepção precisa confirmar o agendamento. Procure um atendente.")
    item = appointments[0]
    return item, validate_arrival(db, item)


@router.post("/totem/facial/identificar")
def identify(data: Query, request: Request, response: Response, db: DatabaseSession):
    box = enabled(request)
    # The identity decision uses active authorized templates, independent of the appointment.
    stored = db.exec(select(Biometric).join(Visitor).where(
        Visitor.ativo, Biometric.expira_em > utc_now())).all()
    try:
        ranked = sorted(
            (min(dist(data.descritor, sample) for sample in json.loads(
                box.decrypt(item.embedding_criptografado))), item.id, item.visitante_id)
            for item in stored
        )
    except InvalidToken as error:
        raise HTTPException(503, "Identificação indisponível. Use o código ou procure a recepção.") from error
    if not ranked or ranked[0][0] > .48 or (len(ranked) > 1 and ranked[1][0] - ranked[0][0] < .06):
        raise HTTPException(422, "Identificação inconclusiva. Use o código ou procure a recepção.")
    _, biometric_id, visitor_id = ranked[0]
    item, visitor = appointment_for_face(db, visitor_id)
    proof = box.encrypt(f"chegada:{item.id}:{item.codigo}:{biometric_id}".encode()).decode()
    response.set_cookie(COOKIE, proof, max_age=90, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/totem/facial")
    return {"nome": visitor.nome, "inicio": utc(item.inicio).isoformat(), **destination(db, item)}


@router.post("/totem/facial/confirmar", status_code=201)
def confirm(_data: Confirm, request: Request, response: Response, db: DatabaseSession):
    box = enabled(request)
    try:
        purpose, item_id, code, biometric_id = box.decrypt(
            request.cookies.get(COOKIE, "").encode(), ttl=90).decode().split(":")
        if purpose != "chegada":
            raise ValueError
    except (InvalidToken, ValueError) as error:
        raise HTTPException(409, "Identificação expirada. Capture o rosto novamente.") from error
    begin(db)
    item = find(db, Appointment, item_id)
    biometric = db.get(Biometric, biometric_id)
    if (item.codigo != code or biometric is None or biometric.visitante_id != item.visitante_id
            or utc(biometric.expira_em) <= utc_now()):
        raise HTTPException(409, "A identificação mudou. Capture o rosto novamente.")
    validate_arrival(db, item)
    scheduled_arrival(db, item, None, "facial")
    response.delete_cookie(COOKIE, path="/totem/facial")
    return {"mensagem": "Entrada registrada", **destination(db, item)}
