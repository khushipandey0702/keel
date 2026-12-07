import json
from types import SimpleNamespace

import pytest
from freelm import NoProvidersAvailable

from app import agent, main
from app.config import MAX_BYTES


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "retry"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str)
    assert body["error"]["message"]
    assert "Traceback" not in response.text
    return body["error"]


@pytest.mark.parametrize(
    ("filename", "content", "status", "code"),
    [
        ("empty.csv", b"", 400, "BAD_CSV"),
        ("notes.csv", b"This is not a delimited data file", 400, "BAD_CSV"),
        ("header.csv", b"Age,City\n", 400, "BAD_CSV"),
        ("large.csv", None, 413, "FILE_TOO_LARGE"),
        ("notes.txt", b"Age,City\n25,Oslo\n", 400, "BAD_FILE_TYPE"),
        ("invalid.csv", b"\xff\xfe\xfa", 400, "BAD_CSV"),
    ],
)
def test_bad_uploads_use_structured_errors(
    test_client, filename: str, content: bytes | None, status: int, code: str
) -> None:
    if content is None:
        content = b"x" * (MAX_BYTES + 1)
    response = test_client.post(
        "/api/profile",
        files={"file": (filename, content, "text/csv")},
    )

    error = assert_error(response, status, code)
    assert error["retry"] is False


def test_ragged_row_is_skipped_when_usable_rows_remain(
    test_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_agent(profile):
        return {
            "observation": "One usable row remains.",
            "decisions": [],
            "code": "",
            "risks": [],
            "student_explanation": "The malformed row was skipped.",
        }, "test-provider"

    monkeypatch.setattr(main, "run_cleaning_agent", fake_agent)
    response = test_client.post(
        "/api/profile",
        files={
            "file": (
                "ragged.csv",
                b"Age,City\n34,Pune\n35,Delhi,unexpected\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 200
    assert response.json()["profile"]["rows_profiled"] == 1
    assert response.json()["plan"]["observation"] == "One usable row remains."


class FakeProvider:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def chat(self, messages, model):
        self.calls += 1
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(text=response, provider="test-provider")


def install_fake_provider(monkeypatch, provider: FakeProvider) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-not-a-real-key")
    monkeypatch.setattr(
        agent.FreeLLM,
        "from_env",
        classmethod(lambda cls, strategy: provider),
    )


def test_invalid_model_json_twice_returns_structured_error(
    test_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider(["not json", "still not json"])
    install_fake_provider(monkeypatch, provider)
    response = test_client.post(
        "/api/profile",
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    error = assert_error(response, 502, "AI_INVALID_RESPONSE")
    assert error["retry"] is False
    assert provider.calls == 2


def test_no_providers_returns_structured_503_without_network(
    test_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = FakeProvider([NoProvidersAvailable([])])
    install_fake_provider(monkeypatch, provider)
    response = test_client.post(
        "/api/profile",
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    error = assert_error(response, 503, "AI_UNAVAILABLE")
    assert error["retry"] is True
    assert provider.calls == 1


def test_missing_key_returns_structured_503(test_client, monkeypatch) -> None:
    for key in agent.AI_PROVIDER_KEY_NAMES:
        monkeypatch.delenv(key, raising=False)
    response = test_client.post(
        "/api/profile",
        files={"file": ("ok.csv", b"Age,City\n25,Oslo\n", "text/csv")},
    )

    error = assert_error(response, 503, "AI_NOT_CONFIGURED")
    assert error["retry"] is False
