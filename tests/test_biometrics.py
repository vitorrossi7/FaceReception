from datetime import timedelta
from shutil import copyfile

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.database import initialize_database, make_engine
from app.main import create_app
from app.models import Biometric, Role, User, Visitor, utc_now
from app.settings import Settings
from conftest import login
from test_reception import post, setup_visit

SAMPLES = [[value] * 128 for value in (0, .02, .04)]


@pytest.fixture
def facial_client(tmp_path, test_hash):
    settings = Settings(_env_file=None, database_path=tmp_path / "face.sqlite3",
                        facial_habilitado=True, chave_biometrica=Fernet.generate_key().decode())
    api = create_app(settings)
    with TestClient(api) as client:
        with Session(api.state.engine) as db:
            for role in Role:
                db.add(User(nome=role, email=f"{role}@example.com", perfil=role, senha_hash=test_hash))
            db.commit()
        yield client


def headers(client, role=Role.ADMIN):
    return {"Authorization": "Bearer " + login(client, role).json()["access_token"]}


def enroll(client, path, auth):
    response = client.put(path, headers=auth, json={"autorizado": True, "amostras": SAMPLES})
    assert response.status_code == 204, response.text


def test_default_denies_enrollment(client, headers_for):
    auth = headers_for()
    person = post(client, "/visitantes", auth, {"nome": "Alice Teste"})
    route = "/visitantes/" + person["id"] + "/biometria"
    response = client.put(route, headers=auth, json={"autorizado": True, "amostras": SAMPLES})
    assert response.status_code == 403
    assert client.post("/totem/facial/identificar", json={"descritor": SAMPLES[0]}).status_code == 403


def test_facial_match_encryption_confirmation_and_revocation(facial_client):
    client = facial_client
    auth = headers(client)
    references, schedule = setup_visit(client, auth)
    person_id = references["visitante_id"]
    route = "/visitantes/" + person_id + "/biometria"
    assert client.put(route, headers=headers(client, Role.HOST),
                      json={"autorizado": True, "amostras": SAMPLES}).status_code == 403
    assert client.put(route, headers=auth, json={"autorizado": False, "amostras": SAMPLES}).status_code == 422
    enroll(client, route, auth)
    with Session(client.app.state.engine) as db:
        row = db.exec(select(Biometric)).one()
        assert row.embedding_criptografado.startswith(b"gAAAA")
        assert row.autorizado_por
    confirm = "/totem/facial/confirmar"
    identify = "/totem/facial/identificar"
    assert client.post(identify, json={"descritor": SAMPLES[0]}).status_code == 409
    post(client, "/agendamentos", auth, schedule)
    assert client.post(identify, json={"descritor": [1] * 128}).status_code == 422
    assert client.post(confirm, json={"confirmar": True}).status_code == 409
    result = client.post(identify, json={"descritor": SAMPLES[0]})
    assert result.status_code == 200, result.text
    assert set(result.json()) == {"nome", "inicio", "departamento", "andar"}
    assert "HttpOnly" in result.headers["set-cookie"]
    assert client.get("/visitas", headers=auth).json() == []
    assert client.delete(route, headers=auth).status_code == 204
    assert client.post(confirm, json={"confirmar": True}).status_code == 409
    enroll(client, route, auth)
    assert client.post(identify, json={"descritor": SAMPLES[0]}).status_code == 200
    assert client.post(confirm, json={"confirmar": True}).status_code == 201
    assert client.get("/visitas", headers=auth).json()[0]["metodo_identificacao"] == "facial"
    assert client.post(confirm, json={"confirmar": True}).status_code == 409


def test_expiry_and_deactivation(facial_client):
    client = facial_client
    auth = headers(client)
    references, schedule = setup_visit(client, auth)
    route = "/visitantes/" + references["visitante_id"]
    enroll(client, route + "/biometria", auth)
    post(client, "/agendamentos", auth, schedule)
    with Session(client.app.state.engine) as db:
        row = db.exec(select(Biometric)).one()
        row.expira_em = utc_now() - timedelta(seconds=1)
        db.commit()
    assert client.post("/totem/facial/identificar", json={"descritor": SAMPLES[0]}).status_code == 422
    enroll(client, route + "/biometria", auth)
    post(client, route + "/desativar", auth, expected=200)
    with Session(client.app.state.engine) as db:
        assert db.exec(select(Biometric)).first() is None


def test_upgrade_v2_copy_preserves_visitor(tmp_path):
    original = tmp_path / "original.sqlite3"
    upgrade = tmp_path / "copy.sqlite3"
    engine = make_engine(original)
    initialize_database(engine)
    with Session(engine) as db:
        visitor = Visitor(nome="Histórico anterior")
        visitor_id = visitor.id
        db.add(visitor)
        db.commit()
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE biometrias")
        connection.exec_driver_sql("CREATE TABLE biometrias (id TEXT CHECK (0 = 1))")
        connection.exec_driver_sql("PRAGMA user_version = 2")
    engine.dispose()
    copyfile(original, upgrade)
    migrated = make_engine(upgrade)
    try:
        initialize_database(migrated)
        initialize_database(migrated)
        with Session(migrated) as db:
            assert db.get(Visitor, visitor_id).nome == "Histórico anterior"
            assert db.exec(select(Biometric)).all() == []
            assert db.connection().exec_driver_sql("PRAGMA user_version").scalar() == 4
    finally:
        migrated.dispose()


def test_photo_enrollment_and_totem_floor(facial_client):
    client = facial_client
    auth = headers(client)
    references, schedule = setup_visit(client, auth)
    department = client.put("/departamentos/" + references["departamento_id"], headers=auth,
                            json={"nome": "Laboratório", "andar": 3})
    assert department.json()["andar"] == 3
    route = "/visitantes/" + references["visitante_id"] + "/biometria"
    assert client.put(route, headers=auth, json={"autorizado": True, "amostras": [SAMPLES[0]]}).status_code == 204
    post(client, "/agendamentos", auth, schedule)
    result = client.post("/totem/facial/identificar", json={"descritor": SAMPLES[0]})
    assert result.json()["departamento"] == "Laboratório"
    assert result.json()["andar"] == 3
    assert client.post("/totem/facial/confirmar", json={"confirmar": True}).json()["andar"] == 3


def test_self_enrollment_requires_operator_and_cannot_replace(facial_client):
    client = facial_client
    auth = headers(client)
    body = {"email": "VISITA@example.com", "autorizado": True, "amostras": SAMPLES}
    assert client.post("/totem/facial/cadastro", json=body).status_code == 202
    assert client.post("/totem/facial/cadastro", json=body).status_code == 202
    assert client.get("/biometria/solicitacoes").status_code == 401
    rows = client.get("/biometria/solicitacoes", headers=auth).json()
    assert len(rows) == 1 and set(rows[0]) == {"id", "email"}
    action = "/biometria/solicitacoes/" + rows[0]["id"] + "/aprovar"
    assert client.post(action, headers=auth).status_code == 409
    visitor = post(client, "/visitantes", auth, {"nome": "Visitante Teste", "email": "visita@example.com"})
    route = "/visitantes/" + visitor["id"] + "/biometria"
    assert client.get(route, headers=auth).json()["cadastrada"] is False
    assert client.post(action, headers=headers(client, Role.HOST)).status_code == 403
    assert client.post(action, headers=auth).status_code == 204
    assert client.get(route, headers=auth).json()["cadastrada"] is True
    assert client.post("/totem/facial/cadastro", json=body).status_code == 202
    followup = client.get("/biometria/solicitacoes", headers=auth).json()[0]
    assert client.post("/biometria/solicitacoes/" + followup["id"] + "/aprovar", headers=auth).status_code == 409


def test_admin_reset_clears_operational_data_and_preserves_accounts(facial_client):
    from app.models import Appointment, AuditLog, BiometricRequest, Department, Visit

    client = facial_client
    auth = headers(client)
    operator = headers(client, Role.RECEPTIONIST)
    references, schedule = setup_visit(client, auth)
    appointment = post(client, "/agendamentos", auth, schedule)
    post(client, "/agendamentos/" + appointment["id"] + "/entrada", auth)
    enroll(client, "/visitantes/" + references["visitante_id"] + "/biometria", auth)
    assert client.post("/totem/facial/cadastro", json={
        "email": "pendente@example.com", "autorizado": True, "amostras": SAMPLES
    }).status_code == 202
    path = "/administracao/excluir-dados"
    body = {"confirmacao": "EXCLUIR TODOS OS DADOS"}
    assert client.post(path, headers=operator, json=body).status_code == 403
    assert client.post(path, headers=auth, json={"confirmacao": "não"}).status_code == 422
    assert client.get("/agendamentos", headers=auth).json()
    assert client.post(path, headers=auth, json=body).status_code == 204
    with Session(client.app.state.engine) as db:
        for model in (Appointment, Visit, Biometric, BiometricRequest, Department, Visitor):
            assert db.exec(select(model)).first() is None
        logs = db.exec(select(AuditLog)).all()
        assert [item.acao for item in logs] == ["excluir_dados"]
    assert client.get("/auth/me", headers=auth).status_code == 200
    assert client.get("/auth/me", headers=operator).status_code == 200
    assert len(client.get("/usuarios", headers=auth).json()) == len(Role)
