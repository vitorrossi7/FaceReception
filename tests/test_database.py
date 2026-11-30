import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.database import initialize_database, make_engine
from app.models import Biometric, Visit, Visitor, utc_now


def test_initialize_is_repeatable_and_preserves_data(tmp_path):
    engine = make_engine(tmp_path / "init.sqlite3")
    try:
        initialize_database(engine)
        with Session(engine) as db:
            visitor = Visitor(nome="Registro persistente")
            visitor_id = visitor.id
            db.add(visitor)
            db.commit()
        initialize_database(engine)
        assert set(inspect(engine).get_table_names()) == {
            "usuarios", "visitantes", "biometrias", "departamentos",
            "agendamentos", "visitas", "logs_auditoria", "sessoes", "solicitacoes_biometricas",
        }
        with Session(engine) as db:
            assert db.get(Visitor, visitor_id).nome == "Registro persistente"
    finally:
        engine.dispose()


def test_incompatible_schema_fails_without_overwriting(tmp_path):
    engine = make_engine(tmp_path / "legacy.sqlite3")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE legado (id INTEGER)")
        with pytest.raises(RuntimeError, match="Banco incompatível"):
            initialize_database(engine)
        assert inspect(engine).get_table_names() == ["legado"]
    finally:
        engine.dispose()


def test_foreign_keys_and_biometric_storage_block(client):
    with Session(client.app.state.engine) as db:
        db.add(Visit(visitante_id="inexistente"))
        with pytest.raises(IntegrityError, match="FOREIGN KEY"):
            db.commit()
        db.rollback()
        visitor = Visitor(nome="Visitante fictício")
        db.add(visitor)
        db.flush()
        db.add(Biometric(visitante_id=visitor.id, modelo="simulado", versao="1",
                         embedding_criptografado=b"teste", autorizado_em=utc_now()))
        with pytest.raises(IntegrityError, match="biometria_desabilitada"):
            db.commit()


def test_v3_department_receives_default_floor(tmp_path):
    from app.models import Department

    engine = make_engine(tmp_path / "upgrade.sqlite3")
    try:
        initialize_database(engine)
        with Session(engine) as db:
            department = Department(nome="Setor existente")
            item_id = department.id
            db.add(department)
            db.commit()
        with engine.begin() as connection:
            connection.exec_driver_sql("DROP TABLE solicitacoes_biometricas")
            connection.exec_driver_sql("ALTER TABLE departamentos DROP COLUMN andar")
            connection.exec_driver_sql("PRAGMA user_version = 3")
        initialize_database(engine)
        with Session(engine) as db:
            assert db.get(Department, item_id).andar == 1
        assert "solicitacoes_biometricas" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
