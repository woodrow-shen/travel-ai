"""/admin shows and edits every user's data, so it must be off by default and need a login."""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.admin import setup_admin
from app.config import settings
from app.db.session import engine
from app.main import create_app


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def admin_app(monkeypatch) -> FastAPI:
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "ops")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "correct horse")
    app = FastAPI()
    setup_admin(app, engine)
    return app


async def test_admin_is_not_mounted_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_ENABLED", False)
    async with _client(create_app()) as client:
        assert (await client.get("/admin/")).status_code == 404


@pytest.mark.parametrize("path", ["/admin/", "/admin/user/list", "/admin/user/create"])
async def test_admin_redirects_to_login(admin_app, path):
    async with _client(admin_app) as client:
        resp = await client.get(path)
    assert resp.status_code == 302
    assert resp.headers["location"].endswith("/admin/login")


@pytest.mark.parametrize(
    ("username", "password"), [("ops", "wrong"), ("other", "correct horse"), ("", "")]
)
async def test_admin_rejects_wrong_credentials(admin_app, username, password):
    async with _client(admin_app) as client:
        resp = await client.post(
            "/admin/login", data={"username": username, "password": password}
        )
        assert resp.status_code == 400
        assert (await client.get("/admin/")).status_code == 302


async def test_admin_login_and_logout(admin_app):
    async with _client(admin_app) as client:
        await client.post("/admin/login", data={"username": "ops", "password": "correct horse"})
        assert (await client.get("/admin/")).status_code == 200
        await client.get("/admin/logout")
        assert (await client.get("/admin/")).status_code == 302
