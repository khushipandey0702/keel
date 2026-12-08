import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient


FAKE_USER = {"id": "test-user", "email": "test@example.com"}


@pytest.fixture
def fake_user() -> dict[str, str]:
    return dict(FAKE_USER)


@pytest.fixture
def auth_override(monkeypatch: pytest.MonkeyPatch, fake_user: dict[str, str]):
    """Override auth and stub DB calls so existing endpoint tests don't hit Supabase."""
    from app import db
    from app.auth import get_optional_user
    from app.main import app

    async def _fake_user() -> dict[str, str]:
        return fake_user

    async def _bump_usage(user_id: str, limit: int | None = None) -> None:
        return None

    async def _save_project(**kwargs):
        return None

    async def _save_contract(*, project_id: str, contract: dict) -> None:
        return None

    async def _list_projects(user_id: str, limit: int = 20):
        return []

    app.dependency_overrides[get_optional_user] = _fake_user
    monkeypatch.setattr(db, "bump_usage", _bump_usage)
    monkeypatch.setattr(db, "save_project", _save_project)
    monkeypatch.setattr(db, "save_contract", _save_contract)
    monkeypatch.setattr(db, "list_projects", _list_projects)
    # main imported db symbols directly; patch those references too.
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "bump_usage", _bump_usage)
    monkeypatch.setattr(main_mod, "save_project", _save_project)
    monkeypatch.setattr(main_mod, "save_contract", _save_contract)
    monkeypatch.setattr(main_mod, "list_projects", _list_projects)
    try:
        yield fake_user
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def asgi_request(auth_override):
    from app.main import app

    def request(app_obj=None, method: str = "GET", path: str = "/", **request_kwargs):
        # Support both (app, method, path, ...) and (method, path, ...) styles.
        target = app_obj
        if isinstance(app_obj, str):
            # called as (method, path, ...) - unlikely but safe
            raise TypeError("asgi_request expects (app, method, path, ...)")
        if target is None:
            target = app

        async def send_request():
            transport = httpx.ASGITransport(app=target, raise_app_exceptions=False)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                return await client.request(method, path, **request_kwargs)

        return asyncio.run(send_request())

    return request


@pytest.fixture
def test_client(auth_override):
    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def raw_asgi_request():
    """ASGI request helper WITHOUT auth override (for auth tests)."""
    from app.main import app

    def request(app_obj, method: str, path: str, **request_kwargs):
        async def send_request():
            transport = httpx.ASGITransport(app=app_obj, raise_app_exceptions=False)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                return await client.request(method, path, **request_kwargs)

        return asyncio.run(send_request())

    try:
        yield request
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def raw_test_client():
    """TestClient WITHOUT auth override (for auth tests)."""
    from app.main import app

    app.dependency_overrides.clear()
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client
    app.dependency_overrides.clear()
