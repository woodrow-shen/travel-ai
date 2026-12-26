import re
from typing import Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings

# Values published in this repo: anyone could forge unsubscribe links signed with them
_PUBLIC_SECRETS = {"", "change-me-in-production", "your-secret-key-change-in-production"}


class MonitorSettings(BaseSettings):
    ENV: str = "development"

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://travelai:travelai_dev_password@db:5432/travelai"

    # Redis
    REDIS_URL: str = "redis://redis:6379/0"

    # RapidAPI (Kiwi + Google Flights)
    RAPIDAPI_KEY: str = ""
    RAPIDAPI_KIWI_HOST: str = "flights-scraper-real-time.p.rapidapi.com"
    RAPIDAPI_GOOGLE_FLIGHTS_HOST: str = "google-flights-data.p.rapidapi.com"

    # Email
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_FROM: str = "noreply@travel-ai.com"
    EMAIL_FROM_NAME: str = "Travel-AI"

    # Monitoring
    SCAN_INTERVAL_HOURS: int = 4
    BUG_FARE_THRESHOLD: float = 0.5  # 50% below average
    MAX_ROUTES_PER_SCAN: int = 500
    SCAN_CONCURRENCY: int = 10  # max parallel route scans

    SECRET_KEY: str = "change-me-in-production"
    BACKEND_URL: str = "http://localhost:8000"

    @field_validator("DATABASE_URL")
    @classmethod
    def _use_async_driver(cls, url: str) -> str:
        """Hosts such as Railway provide postgres(ql)://, which would pick a sync driver."""
        return re.sub(r"^postgres(ql)?://", "postgresql+asyncpg://", url)

    @model_validator(mode="after")
    def _refuse_public_secret(self) -> Self:
        if self.ENV not in ("development", "test") and self.SECRET_KEY in _PUBLIC_SECRETS:
            raise ValueError(f"SECRET_KEY must be set to a private value when ENV={self.ENV}")
        return self

    model_config = {"env_file": ".env", "extra": "ignore", "hide_input_in_errors": True}


settings = MonitorSettings()
