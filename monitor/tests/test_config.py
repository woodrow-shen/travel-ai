"""Monitor settings: the key signs unsubscribe links, so production needs a real one."""

import pytest
from pydantic import ValidationError

from app.config import MonitorSettings


def _settings(**overrides) -> MonitorSettings:
    return MonitorSettings(
        _env_file=None, **{"ENV": "production", "SECRET_KEY": "a-real-secret", **overrides}
    )


@pytest.mark.parametrize(
    "value", ["", "change-me-in-production", "your-secret-key-change-in-production"]
)
def test_production_rejects_public_default_secret(value):
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        _settings(SECRET_KEY=value)


def test_development_allows_default_secret():
    assert _settings(ENV="development", SECRET_KEY="change-me-in-production")


@pytest.mark.parametrize("url", ["postgres://u:p@h/d", "postgresql://u:p@h/d"])
def test_database_url_uses_the_async_driver(url):
    assert _settings(DATABASE_URL=url).DATABASE_URL == "postgresql+asyncpg://u:p@h/d"


def test_errors_do_not_print_other_secrets():
    """The startup error ends up in logs, so it must not include the settings' values."""
    with pytest.raises(ValidationError) as exc:
        _settings(SECRET_KEY="")
    assert "input_value" not in str(exc.value)
