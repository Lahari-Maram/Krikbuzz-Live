from __future__ import annotations

import logging
import secrets
from functools import lru_cache
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

AppEnv = Literal["development", "test", "production"]

_INSECURE_SECRET_VALUES = {
    "",
    "changeme",
    "change-me",
    "secret",
    "dev-secret",
    "your-secret-here",
}


def normalize_database_url(url: str) -> str:
    """Normalize legacy postgres:// URLs for SQLAlchemy 2.0 compatibility."""
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("DATABASE_URL cannot be empty.")
    if cleaned.startswith("postgres://"):
        return "postgresql://" + cleaned[len("postgres://") :]
    return cleaned


class Settings(BaseSettings):
    """Application settings loaded exclusively from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: AppEnv = "development"
    database_url: str = "sqlite:///./krikbuzz.db"

    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    admin_email: str | None = None
    admin_password: str | None = None
    admin_name: str = "KrikBuzz Admin"

    simulator_enabled: bool = True
    simulator_interval_seconds: float = 3.0
    simulator_lease_seconds: int = 15
    demo_match_id: str = "demo"

    ws_client_queue_size: int = 128
    ws_replay_batch_size: int = 200

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"
    gemini_timeout_seconds: float = 5.0

    chat_moderation_fail_mode: Literal["strict", "local_only"] = "strict"
    chat_rate_limit_max_messages: int = 5
    chat_rate_limit_window_seconds: int = 10
    chat_max_length: int = 500

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def _empty_gemini_key_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("gemini_timeout_seconds")
    @classmethod
    def _validate_gemini_timeout(cls, value: float) -> float:
        if value < 0.5 or value > 30.0:
            raise ValueError("GEMINI_TIMEOUT_SECONDS must be between 0.5 and 30.")
        return value

    @field_validator("chat_rate_limit_max_messages")
    @classmethod
    def _validate_chat_rate_limit_max(cls, value: int) -> int:
        if value < 1 or value > 100:
            raise ValueError("CHAT_RATE_LIMIT_MAX_MESSAGES must be between 1 and 100.")
        return value

    @field_validator("chat_rate_limit_window_seconds")
    @classmethod
    def _validate_chat_rate_limit_window(cls, value: int) -> int:
        if value < 1 or value > 3600:
            raise ValueError("CHAT_RATE_LIMIT_WINDOW_SECONDS must be between 1 and 3600.")
        return value

    @field_validator("chat_max_length")
    @classmethod
    def _validate_chat_max_length(cls, value: int) -> int:
        if value < 1 or value > 2000:
            raise ValueError("CHAT_MAX_LENGTH must be between 1 and 2000.")
        return value

    @field_validator("ws_client_queue_size")
    @classmethod
    def _validate_ws_queue_size(cls, value: int) -> int:
        if value < 1 or value > 10000:
            raise ValueError("WS_CLIENT_QUEUE_SIZE must be between 1 and 10000.")
        return value

    @field_validator("ws_replay_batch_size")
    @classmethod
    def _validate_ws_replay_batch_size(cls, value: int) -> int:
        if value < 1 or value > 1000:
            raise ValueError("WS_REPLAY_BATCH_SIZE must be between 1 and 1000.")
        return value

    @field_validator("simulator_interval_seconds")
    @classmethod
    def _validate_simulator_interval(cls, value: float) -> float:
        if value < 0.05 or value > 60.0:
            raise ValueError("SIMULATOR_INTERVAL_SECONDS must be between 0.05 and 60.")
        return value

    @field_validator("simulator_lease_seconds")
    @classmethod
    def _validate_simulator_lease(cls, value: int) -> int:
        if value < 5 or value > 300:
            raise ValueError("SIMULATOR_LEASE_SECONDS must be between 5 and 300.")
        return value

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("jwt_expire_minutes")
    @classmethod
    def _validate_jwt_expire_minutes(cls, value: int) -> int:
        if value <= 0 or value > 60 * 24 * 30:
            raise ValueError("JWT_EXPIRE_MINUTES must be between 1 and 43200.")
        return value

    @field_validator("jwt_algorithm")
    @classmethod
    def _validate_jwt_algorithm(cls, value: str) -> str:
        allowed = {"HS256", "HS384", "HS512"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"JWT_ALGORITHM must be one of {sorted(allowed)}.")
        return upper

    @field_validator("admin_email", "admin_password", mode="before")
    @classmethod
    def _empty_string_to_none(cls, value: str | None) -> str | None:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    @model_validator(mode="after")
    def _validate_environment_rules(self) -> "Settings":
        # Validate JWT secret strictly in production; generate ephemeral random secret in dev/test.
        raw_secret = self.jwt_secret.strip()
        if self.app_env == "production":
            if raw_secret.lower() in _INSECURE_SECRET_VALUES or len(raw_secret) < 32:
                raise ValueError(
                    "JWT_SECRET must be set to a strong value (>= 32 characters) in production."
                )
            if self.is_sqlite:
                logger.warning(
                    "Running in production with SQLite. Use PostgreSQL via DATABASE_URL for persistence."
                )
            if "*" in self.cors_origins_list:
                raise ValueError(
                    "CORS_ORIGINS cannot contain '*' when APP_ENV=production."
                )
            if self.chat_moderation_fail_mode == "local_only":
                raise ValueError(
                    "CHAT_MODERATION_FAIL_MODE='local_only' is forbidden in production."
                )
            self.jwt_secret = raw_secret
        else:
            if not raw_secret:
                # Avoid any hardcoded secret while keeping local startup functional.
                self.jwt_secret = secrets.token_urlsafe(48)
                logger.warning(
                    "JWT_SECRET is not set; generated an ephemeral random secret for this %s process. "
                    "Set JWT_SECRET in .env to keep tokens valid across restarts.",
                    self.app_env,
                )
            else:
                self.jwt_secret = raw_secret

        # Enforce both admin env vars together if either is supplied.
        if bool(self.admin_email) != bool(self.admin_password):
            raise ValueError(
                "Both ADMIN_EMAIL and ADMIN_PASSWORD must be provided together to seed an admin user."
            )

        return self

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def cors_origins_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
