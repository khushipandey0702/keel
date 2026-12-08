import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from freelm import (
    GoogleAIStudio,
    Groq,
    NoProvidersAvailable,
    OpenRouter,
    ProviderError,
)

from app import agent
from app.agent import parse_json, run_cleaning_agent
from app.config import AI_PROVIDER_KEY_NAMES
from app.errors import AppError

VALID_PLAN = {
    "observation": "Age has missing values.",
    "decisions": [
        {
            "column": "Age",
            "action": "fillna_median",
            "why": "The column is numeric.",
            "risk": "The median may hide unusual values.",
        }
    ],
    "code": "# Fill missing ages with the median.\ndf['Age'] = df['Age'].fillna(df['Age'].median())",
    "risks": ["The median may hide unusual values."],
    "student_explanation": "You can explain why the median is used.",
}


class FakeProvider:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(text=response, provider="fake-provider")


def test_build_freelm_client_uses_ordered_free_providers(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-key")

    client = agent.build_freelm_client()
    try:
        assert client.strategy == "priority"
        assert [type(provider) for provider in client.providers] == [
            GoogleAIStudio,
            Groq,
            OpenRouter,
        ]
        assert [provider.priority for provider in client.providers] == [0, 1, 2]
        assert client.providers[2].free_only is True
    finally:
        client.close()


def test_build_freelm_client_skips_missing_keys(monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    client = agent.build_freelm_client()
    try:
        assert [type(provider) for provider in client.providers] == [Groq]
        assert client.strategy == "priority"
    finally:
        client.close()


def test_check_ai_uses_shared_client_builder(monkeypatch, capsys) -> None:
    script_path = Path(__file__).parents[1] / "scripts" / "check_ai.py"
    spec = importlib.util.spec_from_file_location("check_ai", script_path)
    assert spec is not None and spec.loader is not None
    check_ai = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check_ai)

    calls = []

    class FakeClient:
        def chat(self, messages, model):
            calls.append((messages, model))
            return SimpleNamespace(text="Hi there friend", provider="fake-provider")

        def close(self):
            calls.append("closed")

    fake_client = FakeClient()
    monkeypatch.setattr(check_ai, "load_dotenv", lambda *_args: None)
    monkeypatch.setattr(check_ai, "build_freelm_client", lambda: fake_client)

    assert check_ai.main() == 0
    assert calls == [
        ([{"role": "user", "content": "Say hi in 3 words"}], "chat:fast"),
        "closed",
    ]
    assert capsys.readouterr().out.splitlines() == ["Hi there friend", "fake-provider"]


def test_parse_json_accepts_plain_object() -> None:
    assert parse_json(json.dumps(VALID_PLAN)) == VALID_PLAN


def test_parse_json_accepts_json_fence() -> None:
    fenced = f"```json\n{json.dumps(VALID_PLAN)}\n```"

    assert parse_json(fenced) == VALID_PLAN


def test_agent_repairs_invalid_json_once() -> None:
    provider = FakeProvider(["not json", json.dumps(VALID_PLAN)])

    plan, provider_name = run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert plan["decisions"][0]["action"] == "fillna_median"
    assert provider_name == "fake-provider"
    assert len(provider.calls) == 2
    assert all(call[1] == {"model": "chat:fast"} for call in provider.calls)


def test_agent_parse_failure_logging_is_off_by_default(
    monkeypatch, caplog
) -> None:
    monkeypatch.delenv("KEEL_DEBUG_AI", raising=False)
    caplog.set_level("WARNING", logger="app.agent")
    provider = FakeProvider(["not json", json.dumps(VALID_PLAN)])

    run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert caplog.records == []


def test_agent_logs_only_bounded_parse_failure_details_when_enabled(
    monkeypatch, caplog
) -> None:
    monkeypatch.setenv("KEEL_DEBUG_AI", "1")
    caplog.set_level("WARNING", logger="app.agent")
    profile = {"rows_profiled": 1, "private_marker": "do-not-log-this"}
    provider = FakeProvider(["!" * 350, "still not json"])

    with pytest.raises(AppError, match="after one repair attempt"):
        run_cleaning_agent(profile, llm=provider)

    messages = [record.getMessage() for record in caplog.records]
    assert len(messages) == 2
    assert all("provider=fake-provider" in message for message in messages)
    assert "Expecting value" in messages[0]
    assert "!" * 300 in messages[0]
    assert "!" * 301 not in messages[0]
    assert "still not json" in messages[1]
    assert all("do-not-log-this" not in message for message in messages)


def test_agent_repairs_non_text_model_output() -> None:
    provider = FakeProvider([None, json.dumps(VALID_PLAN)])

    plan, _ = run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert plan["observation"] == VALID_PLAN["observation"]
    assert len(provider.calls) == 2


def test_agent_rejects_non_whitelisted_action() -> None:
    invalid_plan = {**VALID_PLAN, "decisions": [{**VALID_PLAN["decisions"][0], "action": "exec"}]}
    provider = FakeProvider([json.dumps(invalid_plan)])

    with pytest.raises(AppError, match="outside the allowed cleaning list") as error:
        run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert error.value.code == "AI_INVALID_PLAN"
    assert len(provider.calls) == 1


def test_agent_rejects_malformed_output_after_single_repair() -> None:
    provider = FakeProvider(["not json", "still not json"])

    with pytest.raises(AppError, match="after one repair attempt") as error:
        run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert error.value.code == "AI_INVALID_RESPONSE"
    assert len(provider.calls) == 2


@pytest.mark.parametrize(
    "provider_error",
    [
        ProviderError("fake", 503, "offline"),
        NoProvidersAvailable([]),
    ],
)
def test_agent_maps_provider_failures(provider_error: Exception) -> None:
    provider = FakeProvider([provider_error])

    with pytest.raises(AppError) as error:
        run_cleaning_agent({"rows_profiled": 1}, llm=provider)

    assert error.value.code == "AI_UNAVAILABLE"
    assert error.value.status == 503
    assert error.value.retry is True


def test_agent_reports_missing_provider_configuration(monkeypatch) -> None:
    from app import agent

    for name in AI_PROVIDER_KEY_NAMES:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(AppError) as error:
        run_cleaning_agent({"rows_profiled": 1})

    assert error.value.code == "AI_NOT_CONFIGURED"
    assert error.value.status == 503
    assert error.value.retry is False