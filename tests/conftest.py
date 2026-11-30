import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.main import create_app
from app.models import Role, User
from app.security import password_hash
from app.settings import Settings

TEST_PASSWORD = "senha exclusiva para testes"


@pytest.fixture(scope="session")
def test_hash():
    return password_hash.hash(TEST_PASSWORD)


@pytest.fixture
def client(tmp_path, test_hash):
    api = create_app(Settings(_env_file=None, database_path=tmp_path / "test.sqlite3"))
    with TestClient(api) as client:
        with Session(api.state.engine) as db:
            for role in Role:
                db.add(User(nome=role.value, email=f"{role.value}@example.com",
                            senha_hash=test_hash, perfil=role))
            db.commit()
        yield client


def login(client, role=Role.ADMIN, password=TEST_PASSWORD):
    return client.post("/auth/token", data={
        "grant_type": "password",
        "username": f"{role}@example.com",
        "password": password,
    })


@pytest.fixture
def headers_for(client):
    def get_headers(role=Role.ADMIN):
        response = login(client, role)
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return get_headers
