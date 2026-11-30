from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from app.models import Role, utc_now
from conftest import login


def post(client, path, headers, data=None, expected=201):
    response = client.post(path, headers=headers, json=data)
    assert response.status_code == expected, response.text
    return response.json()


def setup_visit(client, headers):
    department = post(client, "/departamentos", headers, {"nome": "Laboratório"})
    visitor = post(client, "/visitantes", headers, {"nome": "Visitante fictícia"})
    host = client.get("/anfitrioes", headers=headers).json()[0]
    references = dict(visitante_id=visitor["id"], departamento_id=department["id"],
                      anfitriao_id=host["id"], finalidade="Apresentação de ADS")
    now = utc_now()
    schedule = dict(**references, inicio=(now - timedelta(minutes=20)).isoformat(),
                    fim=(now + timedelta(minutes=40)).isoformat())
    return references, schedule


def test_full_manual_flow_and_audit(client, headers_for):
    admin = headers_for()
    operator = headers_for(Role.RECEPTIONIST)
    references, schedule = setup_visit(client, admin)
    appointment = post(client, "/agendamentos", operator, schedule)
    path = "/agendamentos/" + appointment["id"]
    day = client.get("/painel", headers=operator).json()
    # The planned start can cross local midnight, so the unfiltered list also proves persistence.
    assert client.get(path, headers=operator).json()["status"] == "agendado"
    assert not day["presentes"]
    visit = post(client, path + "/entrada", operator)
    assert client.post(path + "/entrada", headers=operator).status_code == 409
    assert client.post("/visitas/avulsa", headers=operator, json=references).status_code == 409
    assert client.get("/painel", headers=operator).json()["presentes"][0]["id"] == visit["id"]
    visitor_path = "/visitantes/" + references["visitante_id"]
    post(client, visitor_path + "/desativar", operator, expected=200)
    assert client.delete(visitor_path, headers=admin).status_code == 409
    endpoint = "/visitas/" + visit["id"] + "/saida"
    completed = post(client, endpoint, operator, expected=200)
    assert completed["saida_em"] >= completed["entrada_em"]
    assert client.post(endpoint, headers=operator).status_code == 409
    assert client.post("/agendamentos", headers=operator, json=schedule).status_code == 409
    assert client.get("/visitas?status=concluida", headers=operator).json()[0]["id"] == visit["id"]
    assert "Visitante fictícia" in client.get("/relatorios/visitas.csv", headers=operator).text
    logs = client.get("/auditoria", headers=admin).json()
    assert {"entrada", "saida", "desativar"} <= {item["acao"] for item in logs}


def test_scheduling_and_host_scope(client, headers_for):
    admin = headers_for()
    host = headers_for(Role.HOST)
    references, schedule = setup_visit(client, admin)
    other = post(client, "/usuarios", admin, {"nome": "Segundo anfitrião", "perfil": "anfitriao",
                                             "email": "outro@example.com", "senha": "senha fictícia longa"})
    assert "senha_hash" not in other
    first = post(client, "/agendamentos", admin, schedule)
    second = post(client, "/agendamentos", admin, {**schedule, "anfitriao_id": other["id"]})
    assert client.post("/departamentos", headers=host, json={"nome": "Privado"}).status_code == 403
    assert client.post("/agendamentos", headers=admin, json={**schedule, "fim": schedule["inicio"]}).status_code == 422
    assert [item["id"] for item in client.get("/agendamentos", headers=host).json()] == [first["id"]]
    assert client.get("/agendamentos/" + second["id"], headers=host).status_code == 404
    assert client.get("/relatorios/visitas.csv", headers=host).status_code == 403
    url = "/agendamentos/" + first["id"]
    changed = client.put(url, headers=admin, json={**schedule, "finalidade": "Nova finalidade"}).json()
    assert changed["codigo"] != first["codigo"]
    assert post(client, url + "/cancelar", admin, expected=200)["status"] == "cancelado"
    assert client.post(url + "/entrada", headers=admin).status_code == 409
    assert any(item["acao"] == "reagendar" and "Apresentação" in item["dados_anteriores"]
               for item in client.get("/auditoria", headers=admin).json())
    post(client, "/departamentos/" + references["departamento_id"] + "/desativar", admin, expected=200)
    assert client.get("/departamentos", headers=host).json() == []
    assert client.post("/agendamentos", headers=admin, json=schedule).status_code == 409


def test_competing_walk_ins(client, headers_for):
    headers = headers_for()
    references, _ = setup_visit(client, headers)
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(lambda _: client.post("/visitas/avulsa", headers=headers,
                                                    json=references).status_code, range(2)))
    assert sorted(codes) == [201, 409]
    assert len(client.get("/visitas?status=presente", headers=headers).json()) == 1


def test_totem_and_simulated_identification(client, headers_for):
    headers = headers_for()
    _, schedule = setup_visit(client, headers)
    item = post(client, "/agendamentos", headers, schedule)
    manual = {"codigo": item["codigo"]}
    simulated = {**manual, "metodo": "facial_simulado"}
    assert client.get("/totem/config").json() == {"simular_facial": False}
    assert client.post("/totem/identificar", json=simulated).status_code == 403
    assert client.post("/totem/identificar", json=manual).status_code == 200
    assert client.post("/totem/confirmar", json=manual).status_code == 422
    assert client.get("/visitas", headers=headers).json() == []
    client.app.state.settings.simular_facial = True
    for failure in ("sem_rosto", "multiplos", "camera", "inconclusivo"):
        assert client.post("/totem/identificar", json={**simulated, "resultado": failure}).status_code == 422
        assert client.post("/totem/identificar", json=manual).status_code == 200
    assert client.post("/totem/identificar", json={"metodo": "facial_simulado"}).status_code == 404
    assert set(client.post("/totem/identificar", json=simulated).json()) == {"nome", "inicio", "departamento", "andar"}
    assert client.post("/totem/confirmar", json={**simulated, "confirmar": True}).status_code == 201
    assert client.post("/totem/confirmar", json={**manual, "confirmar": True}).status_code == 409
    visits = client.get("/visitas", headers=headers).json()
    assert visits[0]["metodo_identificacao"] == "facial_simulado"
    assert client.get("/auditoria", headers=headers).json()[0]["origem"] == "totem"


def test_admin_deactivation_revokes_session(client, headers_for):
    admin = headers_for()
    host_headers = headers_for(Role.HOST)
    host = client.get("/auth/me", headers=host_headers).json()
    result = client.put("/usuarios/" + host["id"], headers=admin,
                        json={"nome": host["nome"], "perfil": host["perfil"], "ativo": False})
    assert result.status_code == 200
    assert client.get("/auth/me", headers=host_headers).status_code == 401
    assert login(client, Role.HOST).status_code == 401


def test_interface_assets(client):
    for path in ("/", "/totem", "/assets/reception.css", "/assets/reception.mjs", "/assets/matcher.mjs"):
        assert client.get(path).status_code == 200
    assert "camera=()" in client.get("/totem").headers["Permissions-Policy"]
    assert client.get("/assets/security.py").status_code == 404


def test_totem_revalidates_after_preview(client, headers_for):
    headers = headers_for()
    references, schedule = setup_visit(client, headers)
    cancelled = post(client, "/agendamentos", headers, schedule)
    current = post(client, "/agendamentos", headers, schedule)
    old_code = {"codigo": cancelled["codigo"]}
    code = {"codigo": current["codigo"]}
    assert client.post("/totem/identificar", json=old_code).status_code == 200
    post(client, "/agendamentos/" + cancelled["id"] + "/cancelar", headers, expected=200)
    assert client.post("/totem/confirmar", json={**old_code, "confirmar": True}).status_code == 409
    assert client.post("/totem/identificar", json=code).status_code == 200
    post(client, "/visitantes/" + references["visitante_id"] + "/desativar", headers, expected=200)
    assert client.post("/totem/confirmar", json={**code, "confirmar": True}).status_code == 409
    assert client.get("/visitas", headers=headers).json() == []


def test_manual_totem_and_host_visit_visibility(client, headers_for):
    admin = headers_for()
    host = headers_for(Role.HOST)
    _, schedule = setup_visit(client, admin)
    other = post(client, "/usuarios", admin, {"nome": "Segundo anfitrião", "perfil": "anfitriao",
                                             "email": "outro@example.com", "senha": "senha fictícia longa"})
    appointment = post(client, "/agendamentos", admin, {**schedule, "anfitriao_id": other["id"]})
    code = {"codigo": appointment["codigo"]}
    assert client.post("/totem/identificar", json=code).status_code == 200
    assert client.post("/totem/confirmar", json={**code, "confirmar": True}).status_code == 201
    visit = client.get("/visitas", headers=admin).json()[0]
    assert visit["metodo_identificacao"] == "manual"
    assert client.get("/visitas", headers=host).json() == []
    assert client.get("/visitas/" + visit["id"], headers=host).status_code == 404
