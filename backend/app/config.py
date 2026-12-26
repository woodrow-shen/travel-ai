import re
from pathlib import Path
from typing import Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings

# Resolve .env: prefer project root (../.env) over CWD (.env)
_this_dir = Path(__file__).resolve().parent  # backend/app/
_project_root_env = _this_dir.parent.parent / ".env"  # travel-ai/.env
_backend_env = _this_dir.parent / ".env"  # backend/.env
_env_file = str(_project_root_env) if _project_root_env.is_file() else str(_backend_env)

# Values published in this repo: anyone could forge login tokens signed with them
_PUBLIC_SECRETS = {
    "",
    "change-me-in-production",
    "your-secret-key-change-in-production",
    "your-jwt-secret-change-in-production",
}


class Settings(BaseSettings):
    # Application
    ENV: str = "development"
    DEBUG: bool = True
    SECRET_KEY: str = "change-me-in-production"
    FRONTEND_URL: str = "http://localhost:3000"
    BACKEND_URL: str = "http://localhost:8000"

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://travelai:travelai_dev_password@db:5432/travelai"

    # Redis
    REDIS_URL: str = "redis://redis:6379/0"

    # Google OAuth
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"

    # JWT
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Anthropic
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-5-5"

    # RapidAPI
    RAPIDAPI_KEY: str = ""
    RAPIDAPI_KIWI_HOST: str = "flights-scraper-real-time.p.rapidapi.com"
    RAPIDAPI_GOOGLE_FLIGHTS_HOST: str = "google-flights-data.p.rapidapi.com"
    # Response cache for identical RapidAPI GETs (seconds; 0 disables). Saves quota.
    RAPIDAPI_CACHE_TTL: int = 1800

    # Email
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_FROM: str = "noreply@travel-ai.com"
    EMAIL_FROM_NAME: str = "Travel-AI"

    # Tier switch (dev/test only)
    ALLOW_TIER_SWITCH: bool = False

    # Admin panel (dev/ops only): reads and edits all data, so off unless a password is set
    ADMIN_ENABLED: bool = False
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = ""

    @field_validator("DATABASE_URL")
    @classmethod
    def _use_async_driver(cls, url: str) -> str:
        """Hosts such as Railway provide postgres(ql)://, which would pick a sync driver."""
        return re.sub(r"^postgres(ql)?://", "postgresql+asyncpg://", url)

    @model_validator(mode="after")
    def _refuse_unsafe_values(self) -> Self:
        if not self.is_development:
            for name in ("SECRET_KEY", "JWT_SECRET_KEY"):
                if getattr(self, name) in _PUBLIC_SECRETS:
                    raise ValueError(f"{name} must be set to a private value when ENV={self.ENV}")
        if self.ADMIN_ENABLED and not self.ADMIN_PASSWORD:
            raise ValueError("ADMIN_PASSWORD must be set when ADMIN_ENABLED=true")
        return self

    @property
    def is_development(self) -> bool:
        return self.ENV in ("development", "test")

    model_config = {"env_file": _env_file, "extra": "ignore", "hide_input_in_errors": True}


settings = Settings()
