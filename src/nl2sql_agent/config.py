"""Configuracoes da aplicacao via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Parametros de ambiente e runtime do agente NL2SQL."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    database_path: Path = Path("data/analytics.duckdb")
    db_dialect: str = "duckdb"
    max_rows: int = Field(default=100, ge=1, le=10_000)
    query_timeout_ms: int = Field(default=5_000, ge=100, le=60_000)
    max_self_correction_retries: int = Field(default=1, ge=0, le=5)
    otel_enabled: bool = False
    sensitive_columns: str = "email,cpf,telefone,password_hash,token"

    @property
    def sensitive_columns_set(self) -> frozenset[str]:
        """Retorna o conjunto normalizado (lowercase) de colunas sensiveis."""
        return frozenset(
            col.strip().lower() for col in self.sensitive_columns.split(",") if col.strip()
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retorna instancia cacheada das configuracoes."""
    return Settings()
