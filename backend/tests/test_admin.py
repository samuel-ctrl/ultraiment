"""POST /api/admin/seed-super-user must never fall back to built-in credentials."""
import pytest
from httpx import AsyncClient

from app.config import settings

URL = "/api/admin/seed-super-user"
AUTH = ("admin", "admin-pass")
BODY = {"login_id": "new.tutor@test.com", "name": "New Tutor", "password": "a-long-password"}


@pytest.fixture(autouse=True)
def _admin_credentials(monkeypatch):
    monkeypatch.setattr(settings, "ADMIN_BASIC_USER", AUTH[0])
    monkeypatch.setattr(settings, "ADMIN_BASIC_PASS", AUTH[1])


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["login_id", "name", "password"])
async def test_every_field_is_required(client: AsyncClient, missing: str):
    body = {k: v for k, v in BODY.items() if k != missing}
    resp = await client.post(URL, json=body, auth=AUTH)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_creates_tutor_who_can_log_in(client: AsyncClient):
    resp = await client.post(URL, json=BODY, auth=AUTH)
    assert resp.status_code == 200
    assert resp.json()["action"] == "created"
    login = await client.post(
        "/api/auth/login", json={"login_id": BODY["login_id"], "password": BODY["password"]}
    )
    assert login.status_code == 200
