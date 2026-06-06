from __future__ import annotations

import os
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    db_url: str = Field(default="sqlite:///data/metaproject.db", validation_alias="DB_URL")
    app_host: str = Field(default="127.0.0.1", validation_alias="APP_HOST")
    app_port: int = Field(default=8000, validation_alias="APP_PORT")
    admin_username: str = Field(default="admin", validation_alias="ADMIN_USERNAME")
    admin_password: str = Field(default="admin", validation_alias="ADMIN_PASSWORD")
    admin_secret_key: str = Field(
        default="module-db-admin-secret", validation_alias="ADMIN_SECRET_KEY"
    )
    sqlite_busy_timeout_ms: int = Field(
        default=5000, validation_alias="SQLITE_BUSY_TIMEOUT_MS"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    @property
    def api_token(self) -> str | None:
        """Secret: read only from the real process environment, not from .env."""
        return os.getenv("API_TOKEN")


@lru_cache
def get_settings() -> Settings:
    return Settings()
