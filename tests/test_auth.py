from datetime import timedelta

import pytest
from sqlmodel import Session, select

from app.models import AuthSession, Role, User, utc_now
from app.security import digest
from conftest import login


def test_login_and_logout(client):
    response = login(client)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json()["expires_in"] > 0
    token = response.json()["access_token"]
    with Session(client.app.state.engine) as db:
        assert db.get(AuthSession, token) is None
        assert db.get(AuthSession, digest(token)) is not None
        assert db.exec(select(User)).first().senha_hash.startswith("$argon2id$")
    headers = {"Authorization": f"Bearer {token}"}
    user = client.get("/auth/me", headers=headers)
    assert user.status_code == 200
    assert set(user.json()) == {"id", "nome", "email", "perfil"}
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_invalid_credentials_are_indistinguishable(client):
    wrong = login(client, password="incorreta")
    unknown = login(client, role="inexistente")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.headers["WWW-Authenticate"] == "Bearer"


def test_missing_and_invalid_tokens(client):
    assert client.get("/visitantes").status_code == 401
    assert client.get("/visitantes", headers={"Authorization": "Bearer " + "a" * 43}).status_code == 401


def test_expired_session(client, headers_for):
    headers = headers_for()
    with Session(client.app.state.engine) as db:
        session = db.exec(select(AuthSession)).one()
        session.expira_em = utc_now() - timedelta(seconds=1)
        db.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_disabled_account_cannot_login_or_use_existing_session(client, headers_for):
    headers = headers_for(Role.RECEPTIONIST)
    with Session(client.app.state.engine) as db:
        user = db.exec(select(User).where(User.perfil == Role.RECEPTIONIST)).one()
        user.ativo = False
        db.commit()
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert login(client, Role.RECEPTIONIST).status_code == 401


def test_role_changes_apply_to_existing_sessions(client, headers_for):
    headers = headers_for(Role.RECEPTIONIST)
    assert client.get("/visitantes", headers=headers).status_code == 200
    with Session(client.app.state.engine) as db:
        user = db.exec(select(User).where(User.perfil == Role.RECEPTIONIST)).one()
        user.perfil = Role.HOST
        db.commit()
    assert client.get("/visitantes", headers=headers).status_code == 403


def test_cli_user_creation_and_duplicate_email(tmp_path, monkeypatch, capsys):
    from fastapi.testclient import TestClient

    from app import cli
    from app.main import create_app
    from conftest import TEST_PASSWORD

    monkeypatch.setenv("FACERECEPTION_DATABASE_PATH", str(tmp_path / "cli.sqlite3"))
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: TEST_PASSWORD)
    monkeypatch.setattr("sys.argv", [
        "cli", "criar-usuario", "--nome", "Admin Local",
        "--email", "Admin@EXAMPLE.COM", "--perfil", "admin",
    ])
    cli.main()
    assert capsys.readouterr().out.strip() == "Usuário criado."
    with TestClient(create_app()) as api:
        assert api.get("/health").json() == {"status": "ok"}
        assert api.get("/openapi.json").status_code == 200
        assert login(api).status_code == 200
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2
    assert "Já existe uma conta" in capsys.readouterr().err


def test_admin_can_create_account_with_short_password(client, headers_for):
    account = {"nome": "Conta Demo", "email": "demo@example.com", "perfil": "recepcionista"}
    headers = headers_for()
    assert client.post("/usuarios", headers=headers, json={**account, "senha": ""}).status_code == 422
    for password in ("1", "a" * 129):
        email = f"demo{len(password)}@example.com"
        assert client.post("/usuarios", headers=headers,
                           json={**account, "email": email, "senha": password}).status_code == 201
        response = client.post("/auth/token", data={"grant_type": "password",
                                                    "username": email, "password": password})
        assert response.status_code == 200
