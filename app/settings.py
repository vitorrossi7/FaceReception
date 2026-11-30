from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="FACERECEPTION_")

    database_path: Path = Path("data/facereception.sqlite3")
    session_minutes: int = Field(default=30, ge=5, le=120)
    simular_facial: bool = False
    timezone: str = "America/Sao_Paulo"
    facial_habilitado: bool = False
    chave_biometrica: SecretStr | None = None
    retencao_biometrica_dias: int = Field(default=30, ge=1, le=365)
