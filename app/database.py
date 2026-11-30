from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, URL, event, inspect
from sqlmodel import Session, SQLModel, create_engine

from app import models as models

SCHEMA_VERSION = 4


def make_engine(path: Path, facial_enabled: bool = False) -> Engine:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.touch(mode=0o600, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(path)), hide_parameters=True)

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _record):
        connection.create_function("biometria_habilitada", 0, lambda: int(facial_enabled))
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA secure_delete = ON")

    return engine


def initialize_database(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
        tables = set(inspect(connection).get_table_names())
        expected = set(SQLModel.metadata.tables)
        if version == SCHEMA_VERSION and expected <= tables:
            return
        if version == 0 and not tables:
            SQLModel.metadata.create_all(connection)
        elif version in (2, 3) and expected - {"solicitacoes_biometricas"} <= tables:
            if "andar" not in {column["name"] for column in inspect(connection).get_columns("departamentos")}:
                connection.exec_driver_sql("ALTER TABLE departamentos ADD COLUMN andar INTEGER NOT NULL DEFAULT 1")
            models.BiometricRequest.__table__.create(connection, checkfirst=True)
            if version == 2:
                if connection.exec_driver_sql("SELECT 1 FROM biometrias LIMIT 1").first():
                    raise RuntimeError("Migração recusada: a tabela biométrica antiga contém registros.")
                connection.exec_driver_sql("DROP TABLE biometrias")
                models.Biometric.__table__.create(connection)
        else:
            raise RuntimeError("Banco incompatível. Faça backup e aplique a migração adequada.")
        for table in ("biometrias", "solicitacoes_biometricas"):
            prefix = "biometria_guard" if table == "biometrias" else "solicitacao_guard"
            for event_name in ("INSERT", "UPDATE"):
                connection.exec_driver_sql(f"""
                    CREATE TRIGGER IF NOT EXISTS {prefix}_{event_name.lower()}
                    BEFORE {event_name} ON {table} WHEN biometria_habilitada() = 0
                    BEGIN SELECT RAISE(ABORT, 'biometria_desabilitada'); END
                """)
        connection.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        yield session


DatabaseSession = Annotated[Session, Depends(get_session)]
