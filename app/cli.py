import argparse
import getpass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.database import initialize_database, make_engine
from app.models import Role, User
from app.schemas import Name, Password
from app.security import password_hash
from app.settings import Settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Administração local do FaceReception")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("criar-usuario")
    create.add_argument("--nome", required=True)
    create.add_argument("--email", required=True)
    create.add_argument("--perfil", type=Role, choices=list(Role), required=True)
    args = parser.parse_args()

    try:
        name = TypeAdapter(Name).validate_python(args.nome)
        email = TypeAdapter(EmailStr).validate_python(args.email).casefold()
        password = TypeAdapter(Password).validate_python(getpass.getpass("Senha: "))
    except ValidationError:
        parser.error("Informe nome e e-mail válidos e uma senha não vazia.")
    if password != getpass.getpass("Confirme a senha: "):
        parser.error("As senhas precisam coincidir.")

    engine = make_engine(Settings().database_path)
    try:
        initialize_database(engine)
        with Session(engine) as db:
            db.add(User(nome=name, email=email, senha_hash=password_hash.hash(password),
                        perfil=args.perfil))
            try:
                db.commit()
            except IntegrityError as error:
                if getattr(error.orig, "sqlite_errorname", "") == "SQLITE_CONSTRAINT_UNIQUE":
                    parser.error("Já existe uma conta com esse e-mail.")
                raise
    finally:
        engine.dispose()

    print("Usuário criado.")


if __name__ == "__main__":
    main()
