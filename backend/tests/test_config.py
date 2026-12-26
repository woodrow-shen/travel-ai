"""Settings must refuse unsafe values in production (the repo, and so its defaults, is public)."""

import pytest
from pydantic import ValidationError

from app.config import Settings

SAFE = {
    "ENV": "production",
    "SECRET_KEY": "a-real-secret",
    "JWT_SECRET_KEY": "another-real-secret",
    "ADMIN_ENABLED": False,
}


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **{**SAFE, **overrides})


def test_production_accepts_real_secrets():
    assert _settings().ENV == "production"


@pytest.mark.parametrize("name", ["SECRET_KEY", "JWT_SECRET_KEY"])
@pytest.mark.parametrize(
    "value",
    [
        "",
        "change-me-in-production",
        "your-secret-key-change-in-production",
        "your-jwt-secret-change-in-production",
    ],
)
def test_production_rejects_public_default_secrets(name, value):
    with pytest.raises(ValidationError, match=name):
        _settings(**{name: value})


def test_development_allows_default_secrets():
    settings = _settings(ENV="development", JWT_SECRET_KEY="change-me-in-production")
    assert settings.is_development


def test_admin_is_off_by_default():
    assert Settings.model_fields["ADMIN_ENABLED"].default is False


def test_admin_needs_a_password():
    with pytest.raises(ValidationError, match="ADMIN_PASSWORD"):
        _settings(ENV="development", ADMIN_ENABLED=True, ADMIN_PASSWORD="")


@pytest.mark.parametrize(
    "url",
    ["postgres://u:p@h:5432/d", "postgresql://u:p@h:5432/d", "postgresql+asyncpg://u:p@h:5432/d"],
)
def test_database_url_uses_the_async_driver(url):
    """Railway provides postgresql://, which SQLAlchemy would open with a sync driver."""
    assert _settings(DATABASE_URL=url).DATABASE_URL == "postgresql+asyncpg://u:p@h:5432/d"


def test_errors_do_not_print_other_secrets():
    """The startup error ends up in logs, so it must not include the settings' values."""
    with pytest.raises(ValidationError) as exc:
        _settings(SECRET_KEY="")
    assert "input_value" not in str(exc.value)
