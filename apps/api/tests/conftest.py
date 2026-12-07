import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def asgi_request():
    def request(app, method: str, path: str, **request_kwargs):
        async def send_request():
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as client:
                return await client.request(method, path, **request_kwargs)

        return asyncio.run(send_request())

    return request


@pytest.fixture
def test_client():
    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client