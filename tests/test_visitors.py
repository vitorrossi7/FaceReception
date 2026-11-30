from datetime import timedelta
from uuid import uuid4

import pytest
from sqlmodel import Session, select

from app.models import Appointment, AuditLog, Department, Role, User, Visit, Visitor, utc_now


def create_visitor(client, headers, **details):
    response = client.post("/visitantes", headers=headers, json={"nome": "Ana Reis", **details})
    assert response.status_code == 201, response.text
    return response.json()


def test_full_lifecycle_and_audit(client, headers_for):
    operator = headers_for(Role.RECEPTIONIST)
    admin = headers_for()
    visitor = create_visitor(client, operator, email="ana@example.com", telefone="+55 48 99999-0000")
    visitor_id = visitor["id"]
    path = f"/visitantes/{visitor_id}"
    assert visitor["ativo"] and visitor["criado_em"].endswith("+00:00")
    assert client.get(path, headers=operator).json() == visitor

    edit = client.patch(path, headers=operator, json={"nome": "  Ana Costa  ", "email": None})
    assert edit.status_code == 200
    assert edit.json()["nome"] == "Ana Costa"
    assert edit.json()["email"] is None
    assert edit.json()["telefone"] == visitor["telefone"]
    assert client.delete(path, headers=admin).status_code == 409

    endpoint = path + "/desativar"
    disabled = client.post(endpoint, headers=operator)
    assert disabled.status_code == 200
    assert disabled.json()["ativo"] is False
    assert disabled.json()["desativado_em"].endswith("+00:00")
    assert client.post(endpoint, headers=operator).json() == disabled.json()
    assert client.get("/visitantes", headers=operator).json() == []
    assert client.get("/visitantes?ativo=false", headers=operator).json() == [disabled.json()]

    assert client.delete(path, headers=operator).status_code == 403
    assert client.delete(path, headers=admin).status_code == 204
    assert client.get(path, headers=operator).status_code == 404
    with Session(client.app.state.engine) as db:
        assert db.get(Visitor, visitor_id) is None
        logs = db.exec(select(AuditLog).order_by(AuditLog.criado_em)).all()
        assert [entry.acao for entry in logs] == ["criar", "editar", "desativar", "excluir"]
        for entry in logs:
            assert entry.entidade_id == visitor_id
            expected_role = Role.ADMIN if entry.acao == "excluir" else Role.RECEPTIONIST
            assert db.get(User, entry.usuario_id).perfil == expected_role


@pytest.mark.parametrize("relation", ["visit", "appointment"])
def test_deletion_preserves_history(client, headers_for, relation):
    headers = headers_for()
    visitor = create_visitor(client, headers)
    visitor_id = visitor["id"]
    path = f"/visitantes/{visitor_id}"
    with Session(client.app.state.engine) as db:
        if relation == "visit":
            record = Visit(visitante_id=visitor_id)
        else:
            host = db.exec(select(User).where(User.perfil == Role.HOST)).one()
            dept = Department(nome="Laboratório")
            db.add(dept)
            db.flush()
            now = utc_now()
            record = Appointment(visitante_id=visitor_id, departamento_id=dept.id,
                                 anfitriao_id=host.id, inicio=now,
                                 fim=now + timedelta(hours=1), finalidade="Reunião")
        db.add(record)
        record_id = record.id
        db.commit()
    assert client.post(path + "/desativar", headers=headers).status_code == 200
    assert client.delete(path, headers=headers).status_code == 409
    assert client.get(path, headers=headers).json()["ativo"] is False
    with Session(client.app.state.engine) as db:
        assert db.get(type(record), record_id) is not None
        assert db.exec(select(AuditLog).where(AuditLog.acao == "excluir")).first() is None


def test_search_pagination_and_literal_wildcards(client, headers_for):
    headers = headers_for()
    ana = create_visitor(client, headers, email="financeiro@example.com")
    eva = create_visitor(client, headers, nome="Eva Lima")
    assert client.get("/visitantes?busca=ANA", headers=headers).json() == [ana]
    assert client.get("/visitantes?busca=financeiro", headers=headers).json() == [ana]
    assert client.get("/visitantes?busca=%25", headers=headers).json() == []
    assert client.get("/visitantes?limite=1", headers=headers).json() == [eva]
    assert client.get("/visitantes?limite=1&offset=1", headers=headers).json() == [ana]


@pytest.mark.parametrize("data", [
    {"nome": "  "}, {"nome": "A" * 121}, {"nome": "Ana", "email": "errado"},
    {"nome": "Ana", "telefone": "1------2"}, {"nome": "Ana", "ativo": False},
    {"nome": "Ana", "embedding": "dado sensível"}, {},
])
def test_post_validation_without_reflecting_inputs(client, headers_for, data):
    response = client.post("/visitantes", headers=headers_for(), json=data)
    assert response.status_code == 422
    assert all(set(item) == {"loc", "type"} for item in response.json()["detail"])
    assert "dado sensível" not in response.text


def test_patch_validation_and_bad_paths(client, headers_for):
    headers = headers_for()
    visitor = create_visitor(client, headers)
    path = "/visitantes/" + visitor["id"]
    for data in ({}, {"nome": None}, {"ativo": True}, {"telefone": "abc"}):
        assert client.patch(path, headers=headers, json=data).status_code == 422
    assert client.get("/visitantes/invalido", headers=headers).status_code == 422
    assert client.get(f"/visitantes/{uuid4()}", headers=headers).status_code == 404
    assert client.get("/visitantes?limite=101", headers=headers).status_code == 422


def test_host_has_no_visitor_access(client, headers_for):
    headers = headers_for(Role.HOST)
    path = f"/visitantes/{uuid4()}"
    for method, route, kwargs in [
        ("GET", "/visitantes", {}), ("GET", path, {}),
        ("POST", "/visitantes", {"json": {"nome": "Ana"}}),
        ("PATCH", path, {"json": {"nome": "Ana"}}),
        ("POST", path + "/desativar", {}), ("DELETE", path, {}),
    ]:
        assert client.request(method, route, headers=headers, **kwargs).status_code == 403


def test_concurrent_deactivation_has_one_audit_event(client, headers_for):
    from concurrent.futures import ThreadPoolExecutor

    headers = headers_for()
    visitor = create_visitor(client, headers)
    path = f"/visitantes/{visitor['id']}/desativar"
    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(client.post, path, headers=headers) for _ in range(2)]
        first, second = [request.result() for request in requests]
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    with Session(client.app.state.engine) as db:
        assert len(db.exec(select(AuditLog).where(AuditLog.acao == "desativar")).all()) == 1
