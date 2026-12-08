import httpx
import pytest

from app import main
from app.config import MAX_BYTES


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "retry"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    assert "Traceback" not in response.text
    return body["error"]


def _enable_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.auth as auth_mod

    monkeypatch.setattr(auth_mod, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(auth_mod, "SUPABASE_ANON_KEY", "anon-test-key")


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class _FakeAsyncClient:
    def __init__(self, *, response: _FakeResponse | None = None, exc: Exception | None = None):
        self._response = response
        self._exc = exc
        self.calls: list[dict] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url: str, headers=None):
        self.calls.append({"method": "GET", "url": url, "headers": headers})
        if self._exc:
            raise self._exc
        return self._response

    async def post(self, url: str, headers=None, json=None):
        self.calls.append({"method": "POST", "url": url, "headers": headers, "json": json})
        if self._exc:
            raise self._exc
        return self._response


def test_profile_missing_auth_returns_401(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_auth(monkeypatch)

    def unexpected_agent_call(profile):
        pytest.fail("AI provider must not be called when auth is missing")

    monkeypatch.setattr(main, "run_cleaning_agent", unexpected_agent_call)
    response = raw_test_client.post(
        "/api/profile",
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    assert_error(response, 401, "AUTH_MISSING")


def test_eda_missing_auth_returns_401(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_auth(monkeypatch)
    response = raw_test_client.post(
        "/api/eda",
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )
    assert_error(response, 401, "AUTH_MISSING")


def test_contract_missing_auth_returns_401(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_auth(monkeypatch)
    response = raw_test_client.post(
        "/api/contract",
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )
    assert_error(response, 401, "AUTH_MISSING")


def test_invalid_token_returns_401(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_auth(monkeypatch)
    import app.auth as auth_mod

    fake = _FakeAsyncClient(response=_FakeResponse(401, {"message": "invalid"}))
    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", lambda timeout=10: fake)

    response = raw_test_client.post(
        "/api/profile",
        headers={"Authorization": "Bearer bad-token"},
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    err = assert_error(response, 401, "AUTH_INVALID")
    assert err["retry"] is False
    assert fake.calls and fake.calls[0]["url"].endswith("/auth/v1/user")


def test_supabase_unreachable_returns_503(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_auth(monkeypatch)
    import app.auth as auth_mod

    fake = _FakeAsyncClient(exc=httpx.ReadTimeout("timeout"))
    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", lambda timeout=10: fake)

    response = raw_test_client.post(
        "/api/profile",
        headers={"Authorization": "Bearer good-token"},
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    err = assert_error(response, 503, "AUTH_UNAVAILABLE")
    assert err["retry"] is True


def test_quota_exceeded_returns_429_and_model_not_called(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_auth(monkeypatch)
    import app.auth as auth_mod
    from app.errors import AppError

    # Valid auth.
    fake_auth = _FakeAsyncClient(response=_FakeResponse(200, {"id": "user-1", "email": "u@example.com"}))
    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", lambda timeout=10: fake_auth)

    async def deny_quota(user_id: str, limit: int | None = None) -> None:
        raise AppError("QUOTA_EXCEEDED", "Free AI calls used up for today. Try again after 00:00 UTC.", 429, retry=False)

    monkeypatch.setattr(main, "bump_usage", deny_quota)

    def unexpected_agent_call(profile):
        pytest.fail("AI provider must not be called when quota is exceeded")

    monkeypatch.setattr(main, "run_cleaning_agent", unexpected_agent_call)

    response = raw_test_client.post(
        "/api/profile",
        headers={"Authorization": "Bearer good-token"},
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    err = assert_error(response, 429, "QUOTA_EXCEEDED")
    assert err["retry"] is False


def test_supabase_save_failure_still_returns_200_with_saved_false(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_auth(monkeypatch)
    import app.auth as auth_mod

    # Valid auth.
    fake_auth = _FakeAsyncClient(response=_FakeResponse(200, {"id": "user-1", "email": "u@example.com"}))
    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", lambda timeout=10: fake_auth)

    async def allow_quota(user_id: str, limit: int | None = None) -> None:
        return None

    async def failing_save(**kwargs):
        return None  # DB layer already swallows save failure and returns None

    fake_plan = {
        "observation": "Age has missing values.",
        "decisions": [],
        "code": "# no-op",
        "risks": [],
        "student_explanation": "No changes needed.",
    }

    def fake_agent(profile):
        return fake_plan, "fake-provider"

    monkeypatch.setattr(main, "bump_usage", allow_quota)
    monkeypatch.setattr(main, "save_project", failing_save)
    monkeypatch.setattr(main, "run_cleaning_agent", fake_agent)

    response = raw_test_client.post(
        "/api/profile",
        headers={"Authorization": "Bearer good-token"},
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["project"] is None
    assert body["profile"]["rows_profiled"] == 1
    assert body["provider"] == "fake-provider"


def test_require_auth_true_missing_config_returns_503_and_never_calls_model(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.auth as auth_mod
    import app.db as db_mod

    monkeypatch.setattr(auth_mod, "REQUIRE_AUTH", True)
    monkeypatch.setattr(auth_mod, "SUPABASE_URL", "")
    monkeypatch.setattr(auth_mod, "SUPABASE_ANON_KEY", "")
    monkeypatch.setattr(auth_mod, "SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setattr(db_mod, "REQUIRE_AUTH", True)
    monkeypatch.setattr(db_mod, "SUPABASE_URL", "")
    monkeypatch.setattr(db_mod, "SUPABASE_SERVICE_ROLE_KEY", "")

    def unexpected_agent_call(profile):
        pytest.fail("AI provider must not be called when auth is not configured")

    monkeypatch.setattr(main, "run_cleaning_agent", unexpected_agent_call)

    response = raw_test_client.post(
        "/api/profile",
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    err = assert_error(response, 503, "AUTH_NOT_CONFIGURED")
    assert err["retry"] is False


def test_require_auth_true_quota_check_fails_closed(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.auth as auth_mod
    import app.db as db_mod

    # Auth configured/valid so request reaches quota check.
    monkeypatch.setattr(auth_mod, "REQUIRE_AUTH", True)
    monkeypatch.setattr(auth_mod, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(auth_mod, "SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.setattr(auth_mod, "SUPABASE_SERVICE_ROLE_KEY", "service-role-key")
    fake_auth = _FakeAsyncClient(response=_FakeResponse(200, {"id": "user-1", "email": "u@example.com"}))
    monkeypatch.setattr(auth_mod.httpx, "AsyncClient", lambda timeout=10: fake_auth)

    # DB/quota config missing -> fail closed.
    monkeypatch.setattr(db_mod, "REQUIRE_AUTH", True)
    monkeypatch.setattr(db_mod, "SUPABASE_URL", "")
    monkeypatch.setattr(db_mod, "SUPABASE_SERVICE_ROLE_KEY", "")
    # Use real bump_usage to prove it fails closed.
    monkeypatch.setattr(main, "bump_usage", db_mod.bump_usage)

    def unexpected_agent_call(profile):
        pytest.fail("AI provider must not be called when quota check fails closed")

    monkeypatch.setattr(main, "run_cleaning_agent", unexpected_agent_call)

    response = raw_test_client.post(
        "/api/profile",
        headers={"Authorization": "Bearer good-token"},
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    err = assert_error(response, 503, "AUTH_NOT_CONFIGURED")
    assert err["retry"] is False


def test_contract_check_missing_auth_returns_401(raw_test_client, monkeypatch: pytest.MonkeyPatch) -> None:
    _enable_auth(monkeypatch)

    response = raw_test_client.post(
        "/api/contract/check",
        data={"contract": "{\"columns\": {\"Age\": {\"dtype\": \"int64\", \"max_null_pct\": 0}}}"},
        files={"file": ("ok.csv", b"Age\n1\n", "text/csv")},
    )

    assert_error(response, 401, "AUTH_MISSING")
